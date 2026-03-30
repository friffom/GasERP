from typing import Any, Optional
from django.contrib import admin
from django.contrib import messages
from django.utils.html import format_html
from django.utils import timezone
from django.urls import path, reverse
from django.http import HttpRequest, HttpResponse
from django.template.loader import render_to_string
from django.shortcuts import get_object_or_404
from django.db.models.query import QuerySet

from .models import (
    TipoEnvase, ProductoGas, Cliente, CuentaEnvaseCliente,
    Camion, Chofer, HojaDeRuta, MetodoPago, Liquidacion,
    VentaDetalle, RetornoEnvaseDetalle, PagoDetalle, EventoFinanciero, ConciliacionPago,
    Proveedor, CuentaEnvaseProveedor, RecepcionPlanta, 
    RecepcionDetalleLleno, RecepcionDetalleVacio, ArqueoDetalle, ArqueoInventario,
    TurnoCaja, MovimientoCaja, ConceptoMovimiento
)

@admin.action(description='⚙️ FASE 2: Calcular Pre-Cuadratura (Borrador)')
def calcular_pre_cuadratura(modeladmin: admin.ModelAdmin, request: HttpRequest, queryset: QuerySet) -> None:
    for liq in queryset:
        try:
            liq.calcular_pre_cuadratura()
        except ValueError as e:
            modeladmin.message_user(request, f"❌ {str(e)}", level=messages.ERROR)
            continue
    modeladmin.message_user(request, "✅ Pre-cuadratura calculada.", level=messages.SUCCESS)

@admin.action(description='🔒 FASE 3: Sellar Liquidación (INMUTABLE)')
def sellar_liquidacion(modeladmin: admin.ModelAdmin, request: HttpRequest, queryset: QuerySet) -> None:
    for liq in queryset:
        try:
            liq.sellar()
        except ValueError as e:
            modeladmin.message_user(request, f"❌ {str(e)}", level=messages.ERROR)
            continue
        except Exception as e:
            modeladmin.message_user(request, f"❌ Error interno sellando {liq.id}: {str(e)}", level=messages.ERROR)
            continue
    modeladmin.message_user(request, "🔨 Liquidaciones SELLADAS.", level=messages.SUCCESS)

@admin.action(description='🔒 SELLAR RECEPCIÓN (Actualiza Deuda)')
def sellar_recepcion(modeladmin: admin.ModelAdmin, request: HttpRequest, queryset: QuerySet) -> None:
    for rec in queryset:
        rec.sellar()
    modeladmin.message_user(request, "✅ Recepciones selladas.", level=messages.SUCCESS)

@admin.action(description='⚙️ FASE 2: Calcular Diferencias Reales')
def calcular_arqueo(modeladmin: admin.ModelAdmin, request: HttpRequest, queryset: QuerySet) -> None:
    for arqueo in queryset:
        try:
            arqueo.calcular()
        except ValueError as e:
            modeladmin.message_user(request, f"❌ {str(e)}", level=messages.ERROR)
            continue
    modeladmin.message_user(request, "✅ Diferencias calculadas.", level=messages.SUCCESS)

@admin.action(description='🔒 FASE 3: Sellar Arqueo (Ajustar Inventario)')
def sellar_arqueo(modeladmin: admin.ModelAdmin, request: HttpRequest, queryset: QuerySet) -> None:
    for arqueo in queryset:
        try:
            arqueo.sellar()
        except ValueError as e:
            modeladmin.message_user(request, f"❌ {str(e)}", level=messages.ERROR)
            continue
    modeladmin.message_user(request, "🔨 Arqueo SELLADO.", level=messages.SUCCESS)

@admin.action(description='⚙️ FASE 1: Calcular Cuadratura de Caja')
def calcular_turno(modeladmin: admin.ModelAdmin, request: HttpRequest, queryset: QuerySet) -> None:
    for turno in queryset:
        try:
            turno.calcular()
        except ValueError as e:
            modeladmin.message_user(request, f"❌ {str(e)}", level=messages.ERROR)
            continue
    modeladmin.message_user(request, "✅ Cuadratura calculada.", level=messages.SUCCESS)

@admin.action(description='🔒 FASE 2: Sellar Turno (INMUTABLE)')
def sellar_turno(modeladmin: admin.ModelAdmin, request: HttpRequest, queryset: QuerySet) -> None:
    for turno in queryset:
        try:
            turno.sellar()
        except ValueError as e:
            modeladmin.message_user(request, f"❌ {str(e)}", level=messages.ERROR)
            continue
    modeladmin.message_user(request, "🔨 Turno SELLADO.", level=messages.SUCCESS)


@admin.register(TipoEnvase)
class TipoEnvaseAdmin(admin.ModelAdmin):
    list_display = ('nombre', 'kilos', 'valor_reposicion')
    search_fields = ('nombre',)

@admin.register(ProductoGas)
class ProductoGasAdmin(admin.ModelAdmin):
    list_display = ('nombre', 'tipo_envase_requerido', 'precio_venta_base')
    list_filter = ('tipo_envase_requerido',)
    search_fields = ('nombre',)
    autocomplete_fields = ('tipo_envase_requerido',)
    list_select_related = ('tipo_envase_requerido',)

class CuentaEnvaseInline(admin.TabularInline):
    model = CuentaEnvaseCliente
    extra = 0
    readonly_fields = ('saldo_envases',)
    autocomplete_fields = ('tipo_envase',)

@admin.register(Cliente)
class ClienteAdmin(admin.ModelAdmin):
    list_display = ('rut', 'razon_social', 'boton_cartola')
    search_fields = ('rut', 'razon_social')
    inlines = [CuentaEnvaseInline]

    def get_urls(self) -> list:
        urls = super().get_urls()
        custom_urls = [
            path('<int:cliente_id>/cartola/', self.admin_site.admin_view(self.imprimir_cartola), name='imprimir-cartola'),
        ]
        return custom_urls + urls

    @admin.display(description='Acciones')
    def boton_cartola(self, obj: Cliente) -> str:
        url = reverse('admin:imprimir-cartola', args=[obj.id])
        return format_html('<a class="button" href="{}" target="_blank" style="background-color: #28a745; color: white;">📄 Generar Cartola</a>', url)

    def imprimir_cartola(self, request: HttpRequest, cliente_id: int) -> HttpResponse:
        cliente = get_object_or_404(Cliente, id=cliente_id)
        cargos_vivos = EventoFinanciero.objects.filter(
            tipo_actor='CLIENTE', actor_id=cliente.id, tipo_movimiento='CARGO', saldo_pendiente__gt=0
        ).order_by('fecha_hora')
        deuda_total_pesos = sum(cargo.saldo_pendiente for cargo in cargos_vivos)
        fierros = cliente.cuentas_envases.filter(saldo_envases__gt=0)
        
        context = {'cliente': cliente, 'cargos': cargos_vivos, 'deuda_total': deuda_total_pesos, 'fierros': fierros, 'fecha_hoy': timezone.now()}
        return HttpResponse(render_to_string('admin/operaciones/cliente/cartola.html', context))

@admin.register(Camion)
class CamionAdmin(admin.ModelAdmin):
    list_display = ('patente', 'marca_modelo', 'en_taller')
    list_filter = ('en_taller',)
    search_fields = ('patente',)

@admin.register(Chofer)
class ChoferAdmin(admin.ModelAdmin):
    list_display = ('nombre', 'rut', 'saldo_deuda_pesos', 'activo')
    search_fields = ('nombre', 'rut')

@admin.register(MetodoPago)
class MetodoPagoAdmin(admin.ModelAdmin):
    list_display = ('nombre', 'es_dinero_real', 'exige_codigo_referencia', 'es_credito_cliente')
    search_fields = ('nombre',)

class VentaDetalleInline(admin.TabularInline):
    model = VentaDetalle
    extra = 0
    autocomplete_fields = ('producto', 'cliente')
    def has_change_permission(self, request: HttpRequest, obj: Optional[Any] = None) -> bool:
        if obj and obj.estado == 'SELLADA': return False
        return True
    def has_delete_permission(self, request: HttpRequest, obj: Optional[Any] = None) -> bool:
        if obj and obj.estado == 'SELLADA': return False
        return True
    def has_add_permission(self, request: HttpRequest, obj: Optional[Any] = None) -> bool:
        if obj and obj.estado == 'SELLADA': return False
        return True

class RetornoEnvaseInline(admin.TabularInline):
    model = RetornoEnvaseDetalle
    extra = 0
    autocomplete_fields = ('tipo_envase', 'cliente_origen')
    def has_change_permission(self, request: HttpRequest, obj: Optional[Any] = None) -> bool:
        if obj and obj.estado == 'SELLADA': return False
        return True
    def has_delete_permission(self, request: HttpRequest, obj: Optional[Any] = None) -> bool:
        if obj and obj.estado == 'SELLADA': return False
        return True
    def has_add_permission(self, request: HttpRequest, obj: Optional[Any] = None) -> bool:
        if obj and obj.estado == 'SELLADA': return False
        return True

class PagoDetalleInline(admin.TabularInline):
    model = PagoDetalle
    extra = 0
    autocomplete_fields = ('metodo',)
    def has_change_permission(self, request: HttpRequest, obj: Optional[Any] = None) -> bool:
        if obj and obj.estado == 'SELLADA': return False
        return True
    def has_delete_permission(self, request: HttpRequest, obj: Optional[Any] = None) -> bool:
        if obj and obj.estado == 'SELLADA': return False
        return True
    def has_add_permission(self, request: HttpRequest, obj: Optional[Any] = None) -> bool:
        if obj and obj.estado == 'SELLADA': return False
        return True

@admin.register(Liquidacion)
class LiquidacionAdmin(admin.ModelAdmin):
    list_display = ('id', 'hoja_ruta', 'estado', 'ver_diferencia', 'boton_voucher')
    list_filter = ('estado',)
    readonly_fields = ('total_venta_teorica', 'total_recaudado', 'diferencia_final')
    inlines = [VentaDetalleInline, RetornoEnvaseInline, PagoDetalleInline]
    actions = [calcular_pre_cuadratura, sellar_liquidacion]
    list_select_related = ('hoja_ruta', 'hoja_ruta__chofer')
    date_hierarchy = 'hoja_ruta__fecha'

    class Media:
        js = ('admin/js/liquidacion_totales.js',)

    def formfield_for_foreignkey(self, db_field: Any, request: HttpRequest, **kwargs: Any) -> Any:
        if db_field.name == "hoja_ruta":
            kwargs["queryset"] = HojaDeRuta.objects.exclude(estado='CARGANDO')
        return super().formfield_for_foreignkey(db_field, request, **kwargs)

    @admin.display(description='Diferencia (Deuda)')
    def ver_diferencia(self, obj: Liquidacion) -> str:
        if obj.diferencia_final > 0: return format_html('<span style="color: red; font-weight: bold;">FALTAN ${}</span>', obj.diferencia_final)
        elif obj.diferencia_final < 0: return format_html('<span style="color: blue; font-weight: bold;">SOBRAN ${}</span>', abs(obj.diferencia_final))
        return format_html('<span style="color: green; font-weight: bold;">CUADRADO ($0)</span>')

    def get_urls(self) -> list:
        urls = super().get_urls()
        return [path('<int:liquidacion_id>/voucher/', self.admin_site.admin_view(self.imprimir_voucher), name='imprimir-voucher')] + urls

    @admin.display(description='Imprimir')
    def boton_voucher(self, obj: Liquidacion) -> str:
        if obj.estado == 'SELLADA':
            url = reverse('admin:imprimir-voucher', args=[obj.id])
            return format_html('<a class="button" href="{}" target="_blank" style="background-color: #417690; color: white;">🖨️ Voucher</a>', url)
        return "-"

    def imprimir_voucher(self, request: HttpRequest, liquidacion_id: int) -> HttpResponse:
        liq = get_object_or_404(Liquidacion, id=liquidacion_id)
        context = {
            'liq': liq,
            'ventas': liq.ventas.select_related('producto', 'cliente').all(),
            'retornos': liq.envases_retornados.select_related('tipo_envase').all(),
            'pagos': liq.pagos.select_related('metodo').all(),
        }
        return HttpResponse(render_to_string('admin/operaciones/liquidacion/voucher.html', context))

@admin.register(HojaDeRuta)
class HojaDeRutaAdmin(admin.ModelAdmin):
    list_display = ('id', 'fecha', 'camion', 'chofer', 'estado', 'hora_salida', 'hora_llegada')
    list_filter = ('fecha', 'estado', 'camion')
    autocomplete_fields = ('camion', 'chofer')
    list_select_related = ('camion', 'chofer')
    date_hierarchy = 'fecha'

    def get_readonly_fields(self, request: HttpRequest, obj: Optional[Any] = None) -> tuple:
        if obj:
            if obj.estado == 'CERRADA':
                return ('fecha', 'camion', 'chofer', 'estado', 'hora_salida', 'hora_llegada')
            elif obj.estado in ['EN_RUTA', 'RINDIENDO']:
                return ('camion', 'chofer', 'fecha')
        return self.readonly_fields

@admin.register(EventoFinanciero)
class EventoFinancieroAdmin(admin.ModelAdmin):
    list_display = ('fecha_hora', 'tipo_actor', 'actor_id', 'tipo_movimiento', 'monto', 'motivo')
    list_filter = ('tipo_actor', 'tipo_movimiento')
    readonly_fields = ('fecha_hora',)
    date_hierarchy = 'fecha_hora'

class CuentaEnvaseProveedorInline(admin.TabularInline):
    model = CuentaEnvaseProveedor
    extra = 0
    readonly_fields = ('estado_de_deuda',)
    fields = ('tipo_envase', 'saldo_envases', 'estado_de_deuda')
    autocomplete_fields = ('tipo_envase',)

    @admin.display(description='Estado Financiero del Fierro')
    def estado_de_deuda(self, obj: CuentaEnvaseProveedor) -> str:
        if obj.saldo_envases > 0: return format_html('<span style="color: red; font-weight: bold;">⚠️ LA EMPRESA LE DEBE {} FIERROS A LA PLANTA</span>', obj.saldo_envases)
        elif obj.saldo_envases < 0: return format_html('<span style="color: blue; font-weight: bold;">✅ LA PLANTA NOS DEBE {} FIERROS A NOSOTROS</span>', abs(obj.saldo_envases))
        return format_html('<span style="color: green; font-weight: bold;">⚖️ CUADRADO EXACTO (0)</span>')

@admin.register(Proveedor)
class ProveedorAdmin(admin.ModelAdmin):
    list_display = ('rut', 'razon_social')
    inlines = [CuentaEnvaseProveedorInline]
    search_fields = ('razon_social', 'rut')

class RecepcionDetalleLlenoInline(admin.TabularInline):
    model = RecepcionDetalleLleno
    extra = 0
    autocomplete_fields = ('producto',)
    def has_change_permission(self, request: HttpRequest, obj: Optional[Any] = None) -> bool:
        if obj and obj.estado == 'SELLADA': return False
        return True
    def has_delete_permission(self, request: HttpRequest, obj: Optional[Any] = None) -> bool:
        if obj and obj.estado == 'SELLADA': return False
        return True
    def has_add_permission(self, request: HttpRequest, obj: Optional[Any] = None) -> bool:
        if obj and obj.estado == 'SELLADA': return False
        return True

class RecepcionDetalleVacioInline(admin.TabularInline):
    model = RecepcionDetalleVacio
    extra = 0
    autocomplete_fields = ('tipo_envase',)
    def has_change_permission(self, request: HttpRequest, obj: Optional[Any] = None) -> bool:
        if obj and obj.estado == 'SELLADA': return False
        return True
    def has_delete_permission(self, request: HttpRequest, obj: Optional[Any] = None) -> bool:
        if obj and obj.estado == 'SELLADA': return False
        return True
    def has_add_permission(self, request: HttpRequest, obj: Optional[Any] = None) -> bool:
        if obj and obj.estado == 'SELLADA': return False
        return True

@admin.register(RecepcionPlanta)
class RecepcionPlantaAdmin(admin.ModelAdmin):
    list_display = ('numero_guia_fisica', 'fecha', 'proveedor', 'estado', 'costo_total_calculado')
    list_filter = ('estado', 'fecha', 'proveedor')
    readonly_fields = ('costo_total_calculado',)
    inlines = [RecepcionDetalleLlenoInline, RecepcionDetalleVacioInline]
    actions = [sellar_recepcion]
    autocomplete_fields = ('proveedor',)
    list_select_related = ('proveedor',)
    date_hierarchy = 'fecha'

class ArqueoDetalleInline(admin.TabularInline):
    model = ArqueoDetalle
    extra = 0
    readonly_fields = ('cantidad_teorica', 'diferencia')
    autocomplete_fields = ('tipo_envase',)
    def has_change_permission(self, request: HttpRequest, obj: Optional[Any] = None) -> bool:
        if obj and obj.estado == 'SELLADA': return False
        return True
    def has_delete_permission(self, request: HttpRequest, obj: Optional[Any] = None) -> bool:
        if obj and obj.estado == 'SELLADA': return False
        return True
    def has_add_permission(self, request: HttpRequest, obj: Optional[Any] = None) -> bool:
        if obj and obj.estado == 'SELLADA': return False
        return True

@admin.register(ArqueoInventario)
class ArqueoInventarioAdmin(admin.ModelAdmin):
    list_display = ('id', 'fecha_hora', 'digitador', 'estado')
    list_filter = ('estado', 'fecha_hora')
    inlines = [ArqueoDetalleInline]
    actions = [calcular_arqueo, sellar_arqueo]
    date_hierarchy = 'fecha_hora'

@admin.register(ConceptoMovimiento)
class ConceptoMovimientoAdmin(admin.ModelAdmin):
    list_display = ('nombre', 'es_gasto')
    list_filter = ('es_gasto',)
    search_fields = ('nombre',)

class MovimientoCajaInline(admin.TabularInline):
    model = MovimientoCaja
    extra = 0
    autocomplete_fields = ('concepto',)
    def has_change_permission(self, request: HttpRequest, obj: Optional[Any] = None) -> bool:
        if obj and obj.estado == 'CERRADO': return False
        return True
    def has_delete_permission(self, request: HttpRequest, obj: Optional[Any] = None) -> bool:
        if obj and obj.estado == 'CERRADO': return False
        return True
    def has_add_permission(self, request: HttpRequest, obj: Optional[Any] = None) -> bool:
        if obj and obj.estado == 'CERRADO': return False
        return True

@admin.register(TurnoCaja)
class TurnoCajaAdmin(admin.ModelAdmin):
    list_display = ('id', 'fecha_apertura', 'responsable', 'estado', 'ver_diferencia')
    list_filter = ('estado', 'fecha_apertura', 'responsable')
    readonly_fields = ('saldo_teorico_calculado', 'diferencia', 'fecha_cierre')
    inlines = [MovimientoCajaInline]
    actions = [calcular_turno, sellar_turno]
    date_hierarchy = 'fecha_apertura'

    @admin.display(description='Estado Cuadratura')
    def ver_diferencia(self, obj: TurnoCaja) -> str:
        if obj.diferencia is None: return "-"
        if obj.diferencia > 0: return format_html('<span style="color: blue; font-weight: bold;">SOBRAN ${}</span>', obj.diferencia)
        elif obj.diferencia < 0: return format_html('<span style="color: red; font-weight: bold;">FALTAN ${}</span>', abs(obj.diferencia))
        return format_html('<span style="color: green; font-weight: bold;">CUADRADO ($0)</span>')