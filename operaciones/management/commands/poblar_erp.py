import random
from datetime import timedelta
from django.core.management.base import BaseCommand
from django.utils import timezone
from django.db import transaction
from operaciones.models import (
    TipoEnvase, ProductoGas, Cliente, CuentaEnvaseCliente,
    Camion, Chofer, HojaDeRuta, MetodoPago, Liquidacion,
    VentaDetalle, RetornoEnvaseDetalle, PagoDetalle, EventoFinanciero,
    Proveedor, CuentaEnvaseProveedor, RecepcionPlanta, RecepcionDetalleLleno, RecepcionDetalleVacio,
    ConceptoMovimiento, TurnoCaja, MovimientoCaja
)

class Command(BaseCommand):
    help = 'Puebla la base de datos con datos de prueba realistas para probar el ERP'

    def handle(self, *args, **kwargs):
        self.stdout.write(self.style.WARNING("=== Iniciando Poblado de Base de Datos ==="))
        
        with transaction.atomic():
            self._crear_catalogo_base()
            self._crear_actores_fisicos()
            self._crear_clientes_proveedores()
            self._simular_flujo_financiero_y_logistico()
            
        self.stdout.write(self.style.SUCCESS("=== Poblado Exitoso. Sistema Listo para Pruebas ==="))

    def _crear_catalogo_base(self):
        # 1. Los Fierros
        self.env15, _ = TipoEnvase.objects.get_or_create(nombre='Cilindro 15kg', defaults={'kilos': 15.0, 'valor_reposicion': 45000})
        self.env45, _ = TipoEnvase.objects.get_or_create(nombre='Cilindro 45kg', defaults={'kilos': 45.0, 'valor_reposicion': 95000})
        self.env5,  _ = TipoEnvase.objects.get_or_create(nombre='Cilindro 5kg', defaults={'kilos': 5.0, 'valor_reposicion': 30000})

        # 2. El Gas
        self.gas15, _ = ProductoGas.objects.get_or_create(nombre='Recarga 15kg Normal', tipo_envase_requerido=self.env15, defaults={'precio_venta_base': 18500})
        self.gas45, _ = ProductoGas.objects.get_or_create(nombre='Recarga 45kg', tipo_envase_requerido=self.env45, defaults={'precio_venta_base': 65000})
        self.gas5, _  = ProductoGas.objects.get_or_create(nombre='Recarga 5kg', tipo_envase_requerido=self.env5, defaults={'precio_venta_base': 8500})

        # 3. Métodos de Pago
        self.efectivo, _ = MetodoPago.objects.get_or_create(nombre='Efectivo', defaults={'es_dinero_real': True, 'es_credito_cliente': False})
        self.trf, _      = MetodoPago.objects.get_or_create(nombre='Transferencia', defaults={'es_dinero_real': True, 'exige_codigo_referencia': True})
        self.vale, _     = MetodoPago.objects.get_or_create(nombre='Vale Abastible', defaults={'es_dinero_real': False, 'exige_codigo_referencia': True})
        self.fiado, _    = MetodoPago.objects.get_or_create(nombre='Crédito / Fiado', defaults={'es_dinero_real': False, 'es_credito_cliente': True})

        # 4. Conceptos Caja Chica
        self.c_peoneta, _ = ConceptoMovimiento.objects.get_or_create(nombre='Pago Día Peonetas', defaults={'es_gasto': True})
        self.c_comb, _    = ConceptoMovimiento.objects.get_or_create(nombre='Combustible Camiones', defaults={'es_gasto': True})

    def _crear_actores_fisicos(self):
        camiones_data = [
            ('PP-XX-11', 'Hyundai Porter HD35', 40),
            ('KK-YY-22', 'Kia Frontier 2.5', 45),
            ('AA-BB-33', 'Mercedes-Benz Sprinter', 60),
            ('LL-MM-44', 'Peugeot Boxer (Ruta Larga)', 80),
            ('ZZ-ZZ-99', 'Foton Aumark (En Taller)', 50),
        ]
        self.camiones = []
        for patente, modelo, cap in camiones_data:
            c, _ = Camion.objects.get_or_create(patente=patente, defaults={'marca_modelo': modelo, 'capacidad_maxima_cilindros': cap, 'en_taller': 'Taller' in modelo})
            self.camiones.append(c)

        choferes_data = [
            ('15111222-3', 'Franco Distribuidor'),
            ('18444555-K', 'Juan Pérez (El Rápido)'),
            ('19666777-1', 'Luis González'),
            ('14888999-5', 'Mario Cárdenas (Ruta Sur)'),
            ('12333444-8', 'Pedro Fernández (Inactivo)'),
        ]
        self.choferes = []
        for rut, nombre in choferes_data:
            ch, _ = Chofer.objects.get_or_create(rut=rut, defaults={'nombre': nombre, 'activo': 'Inactivo' not in nombre})
            self.choferes.append(ch)

    def _crear_clientes_proveedores(self):
        # Planta
        self.planta, _ = Proveedor.objects.get_or_create(rut='76.543.210-K', defaults={'razon_social': 'Abastible S.A. Planta Central'})

        # Clientes VIP
        self.cliente_casino, _ = Cliente.objects.get_or_create(rut='77.111.222-3', defaults={'razon_social': 'Casino Gran Hotel', 'cupo_credito_pesos': 500000, 'direccion': 'Av. Costanera 1000'})
        self.cliente_liceo, _  = Cliente.objects.get_or_create(rut='60.555.444-2', defaults={'razon_social': 'Liceo Bicentenario (Junaeb)', 'cupo_credito_pesos': 250000, 'direccion': 'Calle Arturo Prat 50'})
        self.cliente_muni, _   = Cliente.objects.get_or_create(rut='69.000.111-K', defaults={'razon_social': 'Municipalidad (Subsidios)', 'cupo_credito_pesos': 1000000})

    def _simular_flujo_financiero_y_logistico(self):
        hoy = timezone.localdate()
        ahora = timezone.now()

        # 1. Abrimos un turno de Caja
        turno, created = TurnoCaja.objects.get_or_create(
            fecha_apertura__date=hoy, responsable='Administradora María',
            defaults={'saldo_apertura': 150000, 'estado': 'ABIERTO'}
        )

        if not created:
            self.stdout.write("La BD ya tiene datos de hoy. Omitiendo duplicidad pesada.")
            return

        # 2. Llegada del Camión de la Planta (Llenando inventario inicial)
        recepcion = RecepcionPlanta.objects.create(fecha=hoy, proveedor=self.planta, numero_guia_fisica='G-999015', estado='BORRADOR')
        RecepcionDetalleLleno.objects.create(recepcion=recepcion, producto=self.gas15, cantidad_real=200, precio_costo_unitario=12500)
        RecepcionDetalleLleno.objects.create(recepcion=recepcion, producto=self.gas45, cantidad_real=50, precio_costo_unitario=45000)
        RecepcionDetalleVacio.objects.create(recepcion=recepcion, tipo_envase=self.env15, cantidad_real=190) # Entregamos menos vacíos = Deuda
        RecepcionDetalleVacio.objects.create(recepcion=recepcion, tipo_envase=self.env45, cantidad_real=50)
        recepcion.sellar()

        # 3. Sacando Camiones a la Calle
        # RUTA 1: JUAN PEREZ (La ruta perfecta)
        ruta1 = HojaDeRuta.objects.create(fecha=hoy, camion=self.camiones[1], chofer=self.choferes[1], estado='CARGANDO', hora_salida=ahora - timedelta(hours=4))
        liq1 = Liquidacion.objects.create(hoja_ruta=ruta1, estado='BORRADOR')
        
        # Vende 15 cilindros normales y 2 de 45kg al Casino
        VentaDetalle.objects.create(liquidacion=liq1, producto=self.gas15, cantidad=15, precio_unitario_cobrado=18500)
        VentaDetalle.objects.create(liquidacion=liq1, producto=self.gas45, cliente=self.cliente_casino, cantidad=2, precio_unitario_cobrado=62000)
        
        # Retornos: Traen misma cantidad de vacíos
        RetornoEnvaseDetalle.objects.create(liquidacion=liq1, tipo_envase=self.env15, cantidad=15)
        RetornoEnvaseDetalle.objects.create(liquidacion=liq1, tipo_envase=self.env45, cantidad=2)
        
        # Pagos: Efectivo, Vale y una Deuda Fiada al Casino
        PagoDetalle.objects.create(liquidacion=liq1, metodo=self.efectivo, monto=277500) # (15 * 18500)
        PagoDetalle.objects.create(liquidacion=liq1, metodo=self.fiado, monto=124000) # Casino nos debe la plata
        
        liq1.calcular_pre_cuadratura()
        # Se genera deuda al cliente Casino por el Fiado
        EventoFinanciero.objects.create(liquidacion_origen=liq1, tipo_actor='CLIENTE', actor_id=self.cliente_casino.id, tipo_movimiento='CARGO', monto=124000, motivo='Fiado Gas 45kg Casino Ruta #1')
        liq1.sellar() # Ruta Cuadrada Perfecta

        # RUTA 2: MARIO CARDENAS (La ruta del desastre - Faltan Fierros y Plata)
        ruta2 = HojaDeRuta.objects.create(fecha=hoy, camion=self.camiones[3], chofer=self.choferes[3], estado='RINDIENDO', hora_salida=ahora - timedelta(hours=8))
        liq2 = Liquidacion.objects.create(hoja_ruta=ruta2, estado='BORRADOR')
        
        # Vende 30 cilindros de 15
        VentaDetalle.objects.create(liquidacion=liq2, producto=self.gas15, cantidad=30, precio_unitario_cobrado=18500)
        
        # Pero solo trajo 28 vacíos (Perdió 2 cilindros en la calle = $90.000)
        RetornoEnvaseDetalle.objects.create(liquidacion=liq2, tipo_envase=self.env15, cantidad=28)
        
        # Pagos: Le entregaron $500.000 en efectivo (Deberían ser $555.000 + los $90.000 de los 2 fierros perdidos)
        PagoDetalle.objects.create(liquidacion=liq2, metodo=self.efectivo, monto=500000)
        
        liq2.calcular_pre_cuadratura()
        # No la sellamos para que el Admin la vea en el listado ("Faltan $145.000")

        # RUTA 3: FRANCO (En terreno ahora mismo)
        ruta3 = HojaDeRuta.objects.create(fecha=hoy, camion=self.camiones[0], chofer=self.choferes[0], estado='EN_RUTA', hora_salida=ahora - timedelta(hours=1))

        # 4. Movimientos en Caja Chica
        MovimientoCaja.objects.create(turno=turno, tipo='EGRESO', concepto=self.c_peoneta, monto=25000, observacion='Adelanto Peoneta Juan')
        MovimientoCaja.objects.create(turno=turno, tipo='EGRESO', concepto=self.c_comb, monto=40000, observacion='Carga Diésel Camión RR-22')

        # 5. Abonar deuda vieja a un cliente (El liceo pagó 100 lucas previas)
        EventoFinanciero.objects.create(tipo_actor='CLIENTE', actor_id=self.cliente_liceo.id, tipo_movimiento='CARGO', monto=200000, motivo='Deuda de Mes Pasado (Importado)')
        EventoFinanciero.objects.create(tipo_actor='CLIENTE', actor_id=self.cliente_liceo.id, tipo_movimiento='ABONO', monto=150000, motivo='Transferencia Directa Banco Santander')
        
        # 6. Dejar Secuestrados 5 cilindros en el Liceo a sabiendas
        CuentaEnvaseCliente.objects.create(cliente=self.cliente_liceo, tipo_envase=self.env15, saldo_envases=5)
        
        self.stdout.write("-> Creación de Transacciones (Planta, Rutas, Clientes, Facturación) Finalizada.")
