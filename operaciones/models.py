import json
from decimal import Decimal
from typing import Any, Dict, Optional, List

from django.db import models, transaction
from django.core.exceptions import ValidationError
from django.db.models import Sum
from django.utils import timezone
from audit.models import LogAuditoria

def _serialize_dict(data: Dict[str, Any]) -> Dict[str, str]:
    return {k: str(v) for k, v in data.items()}

class AutoAuditModel(models.Model):
    class Meta:
        abstract = True

    def save(self, *args: Any, **kwargs: Any) -> None:
        is_new: bool = self.pk is None
        accion: str = 'CREATE' if is_new else 'UPDATE'
        datos_anteriores: Optional[Dict[str, str]] = None
        
        if not is_new:
            try:
                old_instance = self.__class__.objects.get(pk=self.pk)
                datos_anteriores = _serialize_dict({
                    f.name: getattr(old_instance, f.name) 
                    for f in self._meta.fields if not isinstance(getattr(old_instance, f.name), models.Model)
                })
            except self.__class__.DoesNotExist:
                pass
                
        super().save(*args, **kwargs)
        
        datos_nuevos = _serialize_dict({
            f.name: getattr(self, f.name) 
            for f in self._meta.fields if not isinstance(getattr(self, f.name), models.Model)
        })
        
        LogAuditoria.objects.create(
            accion=accion,
            modelo_afectado=self.__class__.__name__,
            registro_id=str(self.pk),
            datos_anteriores=datos_anteriores,
            datos_nuevos=datos_nuevos
        )


class TipoEnvase(models.Model):
    nombre = models.CharField(max_length=50, unique=True)
    kilos = models.DecimalField(max_digits=5, decimal_places=2)
    valor_reposicion = models.IntegerField(help_text="Costo de comprar este fierro vacío a la planta")

    def __str__(self) -> str:
        return self.nombre


class ProductoGas(models.Model):
    nombre = models.CharField(max_length=50)
    tipo_envase_requerido = models.ForeignKey(TipoEnvase, on_delete=models.PROTECT)
    precio_venta_base = models.IntegerField(help_text="Precio al público general")

    def __str__(self) -> str:
        return f"{self.nombre} (${self.precio_venta_base})"


class Cliente(models.Model):
    rut = models.CharField(max_length=12, unique=True)
    razon_social = models.CharField(max_length=150)
    direccion = models.CharField(max_length=200, blank=True)
    telefono = models.CharField(max_length=20, blank=True)
    cupo_credito_pesos = models.IntegerField(default=0, help_text="Límite máximo de deuda en dinero")

    def __str__(self) -> str:
        return f"{self.razon_social} ({self.rut})"


class CuentaEnvaseCliente(models.Model):
    cliente = models.ForeignKey(Cliente, related_name='cuentas_envases', on_delete=models.CASCADE)
    tipo_envase = models.ForeignKey(TipoEnvase, on_delete=models.PROTECT)
    saldo_envases = models.IntegerField(default=0, help_text="Positivo: Cliente debe. Negativo: Empresa debe.")

    class Meta:
        unique_together = ('cliente', 'tipo_envase')

    def __str__(self) -> str:
        return f"{self.cliente.razon_social} | {self.tipo_envase.nombre} -> Saldo: {self.saldo_envases}"


class Camion(models.Model):
    patente = models.CharField(max_length=10, unique=True)
    marca_modelo = models.CharField(max_length=100, blank=True)
    capacidad_maxima_cilindros = models.IntegerField(default=40)
    en_taller = models.BooleanField(default=False)

    def clean(self) -> None:
        super().clean()
        if self.en_taller:
            if self.hojaderuta_set.exclude(estado='CERRADA').exists():
                raise ValidationError("Poka-Yoke: No puedes mandar 'EN TALLER' un camión que tiene una Hoja de Ruta activa.")

    def __str__(self) -> str:
        return f"Camión {self.patente}"


class Chofer(models.Model):
    rut = models.CharField(max_length=12, unique=True)
    nombre = models.CharField(max_length=100)
    saldo_deuda_pesos = models.IntegerField(default=0)
    activo = models.BooleanField(default=True)

    def __str__(self) -> str:
        return self.nombre


class HojaDeRuta(models.Model):
    ESTADOS = [
        ('CARGANDO', 'Cargando en Patio'),
        ('EN_RUTA', 'En Ruta (Bloqueado)'),
        ('RINDIENDO', 'En Proceso de Liquidación'),
        ('CERRADA', 'Liquidada y Cuadrada'),
    ]
    
    fecha = models.DateField()
    camion = models.ForeignKey(Camion, on_delete=models.PROTECT)
    chofer = models.ForeignKey(Chofer, on_delete=models.PROTECT)
    estado = models.CharField(max_length=20, choices=ESTADOS, default='CARGANDO')
    hora_salida = models.DateTimeField(null=True, blank=True)
    hora_llegada = models.DateTimeField(null=True, blank=True)

    class Meta:
        unique_together = ('fecha', 'camion')

    def __str__(self) -> str:
        return f"Ruta {self.id} | {self.fecha} | {self.camion.patente} -> {self.chofer.nombre}"


class MetodoPago(models.Model):
    nombre = models.CharField(max_length=50, unique=True)
    exige_codigo_referencia = models.BooleanField(default=False, help_text="¿Pedir folio/número de operación?")
    es_dinero_real = models.BooleanField(default=True, help_text="Si es Falso, es un vale/cupón para cobrar a terceros")
    es_credito_cliente = models.BooleanField(default=False, help_text="Marcar Válido solo para 'Fiados' (Manda a deuda)")

    def __str__(self) -> str:
        return self.nombre


class Liquidacion(AutoAuditModel):
    ESTADOS_LIQ = [
        ('BORRADOR', 'Fase 1: Ingreso Ciego'),
        ('PRE_CUADRADA', 'Fase 2: Esperando Confirmación del Chofer'),
        ('SELLADA', 'Fase 3: Inmutable y Cerrada'),
    ]

    hoja_ruta = models.OneToOneField(HojaDeRuta, on_delete=models.PROTECT, related_name='liquidacion_ruta')
    estado = models.CharField(max_length=20, choices=ESTADOS_LIQ, default='BORRADOR')
    fecha_hora_cierre = models.DateTimeField(null=True, blank=True)
    
    total_venta_teorica = models.IntegerField(default=0)
    total_recaudado = models.IntegerField(default=0)
    diferencia_final = models.IntegerField(default=0)

    def calcular_pre_cuadratura(self) -> None:
        """
        Calcula el balance teórico y determina si existe una fuga de dinero
        o activos físicos en base a lo entregado y retornado a patio.
        """
        if self.estado == 'SELLADA':
            raise ValueError(f"La Liquidación {self.id} ya está sellada. No se puede recalcular.")

        ventas = self.ventas.select_related('producto__tipo_envase_requerido')
        total_gas: int = sum(venta.subtotal for venta in ventas)
        
        balance_fierros: Dict[TipoEnvase, int] = {}
        for venta in ventas:
            fierro = venta.producto.tipo_envase_requerido
            balance_fierros[fierro] = balance_fierros.get(fierro, 0) - venta.cantidad

        for retorno in self.envases_retornados.select_related('tipo_envase'):
            fierro = retorno.tipo_envase
            balance_fierros[fierro] = balance_fierros.get(fierro, 0) + retorno.cantidad

        deuda_fierros: int = 0
        for fierro, saldo in balance_fierros.items():
            if saldo < 0:
                faltantes = abs(saldo)
                deuda_fierros += (faltantes * fierro.valor_reposicion)

        total_teorico: int = total_gas + deuda_fierros
        total_recaudado: int = self.pagos.aggregate(Sum('monto'))['monto__sum'] or 0

        self.total_venta_teorica = total_teorico
        self.total_recaudado = total_recaudado
        self.diferencia_final = total_teorico - total_recaudado
        self.estado = 'PRE_CUADRADA'
        self.save(update_fields=['total_venta_teorica', 'total_recaudado', 'diferencia_final', 'estado'])

    def sellar(self) -> None:
        if self.estado == 'BORRADOR':
            raise ValueError(f"La Liquidación {self.id} está en Borrador. Calcula la Fase 2 primero.")
        if self.estado == 'SELLADA':
            return

        with transaction.atomic():
            chofer = Chofer.objects.select_for_update().get(pk=self.hoja_ruta.chofer_id)
            
            if self.diferencia_final > 0:
                chofer.saldo_deuda_pesos += self.diferencia_final
                chofer.save(update_fields=['saldo_deuda_pesos'])
                
                EventoFinanciero.objects.create(
                    liquidacion_origen=self,
                    tipo_actor='CHOFER',
                    actor_id=chofer.id,
                    tipo_movimiento='CARGO',
                    monto=self.diferencia_final,
                    motivo=f"Faltante de rendición. Ruta {self.hoja_ruta.id}"
                )
                
            self.estado = 'SELLADA'
            self.fecha_hora_cierre = timezone.now()
            self.save(update_fields=['estado', 'fecha_hora_cierre'])
            
            ruta = HojaDeRuta.objects.select_for_update().get(pk=self.hoja_ruta_id)
            ruta.estado = 'CERRADA'
            ruta.hora_llegada = timezone.now()
            ruta.save(update_fields=['estado', 'hora_llegada'])

    def __str__(self) -> str:
        return f"Liq. Ruta {self.hoja_ruta.id} - {self.get_estado_display()}"


class VentaDetalle(models.Model):
    liquidacion = models.ForeignKey(Liquidacion, on_delete=models.CASCADE, related_name='ventas')
    producto = models.ForeignKey(ProductoGas, on_delete=models.PROTECT)
    cliente = models.ForeignKey(Cliente, on_delete=models.PROTECT, null=True, blank=True)
    cantidad = models.IntegerField()
    precio_unitario_cobrado = models.IntegerField(help_text="El precio EXACTO congelado en ese milisegundo")
    
    @property
    def subtotal(self) -> int:
        return self.cantidad * self.precio_unitario_cobrado

class RetornoEnvaseDetalle(models.Model):
    liquidacion = models.ForeignKey(Liquidacion, on_delete=models.CASCADE, related_name='envases_retornados')
    tipo_envase = models.ForeignKey(TipoEnvase, on_delete=models.PROTECT)
    cliente_origen = models.ForeignKey(Cliente, on_delete=models.PROTECT, null=True, blank=True)
    cantidad = models.IntegerField()

class PagoDetalle(models.Model):
    liquidacion = models.ForeignKey(Liquidacion, on_delete=models.CASCADE, related_name='pagos')
    metodo = models.ForeignKey(MetodoPago, on_delete=models.PROTECT)
    monto = models.IntegerField()
    codigo_referencia = models.CharField(max_length=100, blank=True, null=True)

    def clean(self) -> None:
        super().clean()
        if getattr(self, 'metodo', None) and self.metodo.exige_codigo_referencia and not self.codigo_referencia:
            raise ValidationError(f"El método de pago {self.metodo.nombre} exige un código de referencia.")


class EventoFinanciero(AutoAuditModel):
    TIPO_ACTOR = [
        ('CHOFER', 'Chofer'), 
        ('CLIENTE', 'Cliente Corporativo/Convenio'), 
        ('EMPRESA', 'Distribuidora (Merma/Ajuste Interno)')
    ]
    TIPO_MOVIMIENTO = [('CARGO', 'Aumenta su Deuda'), ('ABONO', 'Disminuye su Deuda')]

    saldo_pendiente = models.IntegerField(default=0, help_text="Para CARGOS: cuánto falta que nos paguen. Para ABONOS: plata a favor del cliente sin usar.")
    
    fecha_hora = models.DateTimeField(auto_now_add=True)
    liquidacion_origen = models.ForeignKey(Liquidacion, on_delete=models.PROTECT, null=True, blank=True)
    tipo_actor = models.CharField(max_length=10, choices=TIPO_ACTOR)
    actor_id = models.IntegerField(help_text="ID del Chofer o Cliente según corresponda")
    tipo_movimiento = models.CharField(max_length=10, choices=TIPO_MOVIMIENTO)
    monto = models.IntegerField()
    motivo = models.CharField(max_length=255)

    def save(self, *args: Any, **kwargs: Any) -> None:
        is_new: bool = self.pk is None
        
        if is_new and self.tipo_movimiento == 'CARGO':
            self.saldo_pendiente = self.monto

        with transaction.atomic():
            super().save(*args, **kwargs)

            if is_new and self.tipo_movimiento == 'ABONO' and self.tipo_actor == 'CLIENTE':
                abono_disponible: int = self.monto
                
                cargos_pendientes = EventoFinanciero.objects.select_for_update().filter(
                    tipo_actor='CLIENTE',
                    actor_id=self.actor_id,
                    tipo_movimiento='CARGO',
                    saldo_pendiente__gt=0
                ).order_by('fecha_hora')

                for cargo in cargos_pendientes:
                    if abono_disponible <= 0:
                        break 

                    monto_a_cubrir: int = min(abono_disponible, cargo.saldo_pendiente)

                    ConciliacionPago.objects.create(
                        cargo=cargo,
                        abono=self,
                        monto_asignado=monto_a_cubrir
                    )

                    cargo.saldo_pendiente -= monto_a_cubrir
                    cargo.save(update_fields=['saldo_pendiente'])
                    abono_disponible -= monto_a_cubrir

                self.saldo_pendiente = abono_disponible
                super().save(update_fields=['saldo_pendiente'])

    def __str__(self) -> str:
        return f"{self.tipo_movimiento} | ${self.monto} | {self.motivo}"

class ConciliacionPago(models.Model):
    fecha_conciliacion = models.DateTimeField(auto_now_add=True)
    cargo = models.ForeignKey(EventoFinanciero, on_delete=models.CASCADE, related_name='abonos_recibidos')
    abono = models.ForeignKey(EventoFinanciero, on_delete=models.CASCADE, related_name='cargos_pagados')
    monto_asignado = models.IntegerField()

    def __str__(self) -> str:
        return f"${self.monto_asignado} del Abono #{self.abono.id} -> Cargo #{self.cargo.id}"


class Proveedor(models.Model):
    rut = models.CharField(max_length=12, unique=True)
    razon_social = models.CharField(max_length=150)
    
    def __str__(self) -> str:
        return self.razon_social


class CuentaEnvaseProveedor(models.Model):
    proveedor = models.ForeignKey(Proveedor, related_name='cuentas_envases', on_delete=models.CASCADE)
    tipo_envase = models.ForeignKey(TipoEnvase, on_delete=models.PROTECT)
    saldo_envases = models.IntegerField(default=0, help_text="Positivo: Nosotros debemos. Negativo: Ellos deben.")

    class Meta:
        unique_together = ('proveedor', 'tipo_envase')

    def __str__(self) -> str:
        return f"Debemos {self.saldo_envases} de {self.tipo_envase.nombre} a {self.proveedor.razon_social}"


class RecepcionPlanta(AutoAuditModel):
    ESTADOS_REC = [
        ('BORRADOR', 'Ingresando Datos (Editable)'),
        ('SELLADA', 'Recepcionada e Ingresada a Inventario'),
    ]

    fecha = models.DateField()
    proveedor = models.ForeignKey(Proveedor, on_delete=models.PROTECT)
    numero_guia_fisica = models.CharField(max_length=50, help_text="El número del papel tachado y firmado")
    estado = models.CharField(max_length=20, choices=ESTADOS_REC, default='BORRADOR')
    costo_total_calculado = models.IntegerField(default=0)

    def sellar(self) -> None:
        if self.estado == 'SELLADA':
            return

        with transaction.atomic():
            costo_total: int = 0

            for lleno in self.llenos_recibidos.select_related('producto__tipo_envase_requerido'):
                costo_total += (lleno.cantidad_real * lleno.precio_costo_unitario)
                fierro = lleno.producto.tipo_envase_requerido
                
                cuenta, _ = CuentaEnvaseProveedor.objects.select_for_update().get_or_create(
                    proveedor=self.proveedor, tipo_envase=fierro
                )
                cuenta.saldo_envases += lleno.cantidad_real
                cuenta.save(update_fields=['saldo_envases'])

            for vacio in self.vacios_entregados.select_related('tipo_envase'):
                fierro = vacio.tipo_envase
                
                cuenta, _ = CuentaEnvaseProveedor.objects.select_for_update().get_or_create(
                    proveedor=self.proveedor, tipo_envase=fierro
                )
                cuenta.saldo_envases -= vacio.cantidad_real
                cuenta.save(update_fields=['saldo_envases'])

            self.costo_total_calculado = costo_total
            self.estado = 'SELLADA'
            self.save(update_fields=['costo_total_calculado', 'estado'])

    def __str__(self) -> str:
        return f"Recepción Guía {self.numero_guia_fisica} - {self.proveedor.razon_social}"

class RecepcionDetalleLleno(models.Model):
    recepcion = models.ForeignKey(RecepcionPlanta, on_delete=models.CASCADE, related_name='llenos_recibidos')
    producto = models.ForeignKey(ProductoGas, on_delete=models.PROTECT)
    cantidad_real = models.IntegerField(help_text="Lo que bajó físicamente, NO lo que dice la guía")
    precio_costo_unitario = models.IntegerField(help_text="A cuánto nos vendió la planta esta carga hoy")

class RecepcionDetalleVacio(models.Model):
    recepcion = models.ForeignKey(RecepcionPlanta, on_delete=models.CASCADE, related_name='vacios_entregados')
    tipo_envase = models.ForeignKey(TipoEnvase, on_delete=models.PROTECT)
    cantidad_real = models.IntegerField(help_text="Los vacíos que subimos al camión")


class ArqueoInventario(AutoAuditModel):
    ESTADOS_ARQUEO = [
        ('BORRADOR', 'Contando en Patio (Fase 1)'),
        ('CALCULADO', 'Diferencias Calculadas (Fase 2)'),
        ('SELLADA', 'Ajuste Aplicado e Inmutable (Fase 3)'),
    ]

    fecha_hora = models.DateTimeField(auto_now_add=True)
    digitador = models.CharField(max_length=50)
    observacion = models.TextField(help_text="Justificación obligatoria si hay diferencias")
    estado = models.CharField(max_length=20, choices=ESTADOS_ARQUEO, default='BORRADOR')

    def calcular(self) -> None:
        if self.estado == 'SELLADA':
            raise ValueError(f"El Arqueo {self.id} ya está sellado.")

        for detalle in self.detalles.select_related('tipo_envase'):
            envase = detalle.tipo_envase
            
            in_llenos = RecepcionDetalleLleno.objects.filter(producto__tipo_envase_requerido=envase, recepcion__estado='SELLADA').aggregate(Sum('cantidad_real'))['cantidad_real__sum'] or 0
            in_retornos = RetornoEnvaseDetalle.objects.filter(tipo_envase=envase, liquidacion__estado='SELLADA').aggregate(Sum('cantidad'))['cantidad__sum'] or 0
            out_ventas = VentaDetalle.objects.filter(producto__tipo_envase_requerido=envase, liquidacion__estado='SELLADA').aggregate(Sum('cantidad'))['cantidad__sum'] or 0
            out_vacios = RecepcionDetalleVacio.objects.filter(tipo_envase=envase, recepcion__estado='SELLADA').aggregate(Sum('cantidad_real'))['cantidad_real__sum'] or 0
            
            ajustes_previos = ArqueoDetalle.objects.filter(tipo_envase=envase, arqueo__estado='SELLADA').aggregate(Sum('diferencia'))['diferencia__sum'] or 0

            teorico: int = (in_llenos + in_retornos) - (out_ventas + out_vacios) + ajustes_previos
            
            detalle.cantidad_teorica = teorico
            detalle.diferencia = detalle.cantidad_fisica_declarada - teorico
            detalle.save(update_fields=['cantidad_teorica', 'diferencia'])
            
        self.estado = 'CALCULADO'
        self.save(update_fields=['estado'])

    def sellar(self) -> None:
        if self.estado != 'CALCULADO':
            raise ValueError(f"Debes calcular el arqueo {self.id} primero.")

        with transaction.atomic():
            costo_perdida_total: int = 0

            for detalle in self.detalles.select_related('tipo_envase'):
                if detalle.diferencia < 0:
                    perdida: int = abs(detalle.diferencia) * detalle.tipo_envase.valor_reposicion
                    costo_perdida_total += perdida

            if costo_perdida_total > 0:
                EventoFinanciero.objects.create(
                    tipo_actor='EMPRESA',
                    actor_id=0,
                    tipo_movimiento='CARGO',
                    monto=costo_perdida_total,
                    motivo=f"Merma de Inventario. Arqueo #{self.id}. {self.observacion}"
                )

            self.estado = 'SELLADA'
            self.save(update_fields=['estado'])

    def __str__(self) -> str:
        return f"Arqueo #{self.id} - {self.fecha_hora.strftime('%d/%m/%Y')} - {self.get_estado_display()}"


class ArqueoDetalle(models.Model):
    arqueo = models.ForeignKey(ArqueoInventario, on_delete=models.CASCADE, related_name='detalles')
    tipo_envase = models.ForeignKey(TipoEnvase, on_delete=models.PROTECT)
    cantidad_teorica = models.IntegerField(null=True, blank=True)
    cantidad_fisica_declarada = models.IntegerField()
    diferencia = models.IntegerField(null=True, blank=True)

    class Meta:
        unique_together = ('arqueo', 'tipo_envase')


class ConceptoMovimiento(models.Model):
    nombre = models.CharField(max_length=100, unique=True)
    es_gasto = models.BooleanField(default=True, help_text="True si saca plata de la caja. False si mete plata extra.")

    def __str__(self) -> str:
        return self.nombre

class TurnoCaja(AutoAuditModel):
    ESTADOS_TURNO = [
        ('ABIERTO', 'Operando (Cajón abierto)'),
        ('CUADRADO', 'Contado y Cuadrado (Borrador de Cierre)'),
        ('CERRADO', 'Turno Sellado y Rendido al Dueño'),
    ]

    fecha_apertura = models.DateTimeField(auto_now_add=True)
    fecha_cierre = models.DateTimeField(null=True, blank=True)
    responsable = models.CharField(max_length=50, help_text="Nombre de quien tiene la llave del cajón hoy")
    saldo_apertura = models.IntegerField(help_text="Billetes físicos al iniciar el turno")
    total_ingresos_rendiciones = models.IntegerField(default=0, help_text="Total de efectivo recibido por ventas en este turno")

    efectivo_fisico_declarado = models.IntegerField(null=True, blank=True, help_text="Lo que la administradora contó con sus manos al irse")
    saldo_teorico_calculado = models.IntegerField(null=True, blank=True, help_text="Lo que el sistema exige que haya")
    diferencia = models.IntegerField(null=True, blank=True, help_text="Negativo es plata robada/perdida")
    
    estado = models.CharField(max_length=20, choices=ESTADOS_TURNO, default='ABIERTO')

    def calcular(self) -> None:
        if self.estado == 'CERRADO':
            raise ValueError(f"El Turno {self.id} ya está sellado.")
        if self.efectivo_fisico_declarado is None:
            raise ValueError(f"El Turno {self.id} necesita que declares el Efectivo Físico primero.")

        total_egresos: int = sum(mov.monto for mov in self.movimientos.filter(tipo__in=['EGRESO', 'REMESA']))
        total_ingresos_extra: int = sum(mov.monto for mov in self.movimientos.filter(tipo='INGRESO'))

        teorico: int = self.saldo_apertura + self.total_ingresos_rendiciones + total_ingresos_extra - total_egresos
        
        self.saldo_teorico_calculado = teorico
        self.diferencia = self.efectivo_fisico_declarado - teorico
        self.estado = 'CUADRADO'
        self.save(update_fields=['saldo_teorico_calculado', 'diferencia', 'estado'])

    def sellar(self) -> None:
        if self.estado != 'CUADRADO':
            raise ValueError(f"Debes calcular el Turno {self.id} primero.")

        with transaction.atomic():
            if self.diferencia < 0:
                perdida: int = abs(self.diferencia)
                EventoFinanciero.objects.create(
                    tipo_actor='EMPRESA',
                    actor_id=0,
                    tipo_movimiento='CARGO',
                    monto=perdida,
                    motivo=f"Faltante de Caja en Oficina. Turno #{self.id} de {self.responsable}"
                )

            self.estado = 'CERRADO'
            self.fecha_cierre = timezone.now()
            self.save(update_fields=['estado', 'fecha_cierre'])

    def __str__(self) -> str:
        return f"Turno {self.id} - {self.responsable} - {self.get_estado_display()}"


class MovimientoCaja(models.Model):
    TIPO_MOVIMIENTO = [
        ('EGRESO', 'Gasto Operacional (Sale plata)'),
        ('INGRESO', 'Ingreso Extraordinario (Entra plata)'),
        ('REMESA', 'Entrega a Dueño / Depósito Banco (Vacía la caja)'),
    ]

    turno = models.ForeignKey(TurnoCaja, on_delete=models.CASCADE, related_name='movimientos')
    fecha_hora = models.DateTimeField(auto_now_add=True)
    tipo = models.CharField(max_length=20, choices=TIPO_MOVIMIENTO)
    concepto = models.ForeignKey(ConceptoMovimiento, on_delete=models.PROTECT, null=True, blank=True)
    monto = models.IntegerField()
    observacion = models.CharField(max_length=200, help_text="Ej: Compra de café, o Entregado a Franco.")

    def __str__(self) -> str:
        return f"{self.tipo} - ${self.monto} ({self.concepto})"