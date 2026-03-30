from typing import Any, Dict, List
from django.shortcuts import render
from django.db.models import Sum
from django.utils import timezone
from django.contrib.auth.decorators import user_passes_test
from django.http import HttpRequest, HttpResponse
from django.contrib.auth.models import AbstractBaseUser, AnonymousUser

from .models import (
    TipoEnvase, RecepcionDetalleLleno, RecepcionDetalleVacio, 
    VentaDetalle, RetornoEnvaseDetalle, CuentaEnvaseCliente, CuentaEnvaseProveedor,
    Chofer
)

def is_supra_admin(user: AnonymousUser | AbstractBaseUser) -> bool:
    if not user.is_authenticated:
        return False
    return user.groups.filter(name='reviewer_supra').exists() or user.is_superuser

MESES_ESPANOL: Dict[int, str] = {
    1: 'Enero', 2: 'Febrero', 3: 'Marzo', 4: 'Abril',
    5: 'Mayo', 6: 'Junio', 7: 'Julio', 8: 'Agosto',
    9: 'Septiembre', 10: 'Octubre', 11: 'Noviembre', 12: 'Diciembre'
}

@user_passes_test(is_supra_admin)
def audit_dashboard(request: HttpRequest) -> HttpResponse:
    container_data: List[Dict[str, Any]] = []

    for container in TipoEnvase.objects.all():
        plant_debt_dict = CuentaEnvaseProveedor.objects.filter(tipo_envase=container).aggregate(Sum('saldo_envases'))
        plant_debt: int = plant_debt_dict['saldo_envases__sum'] or 0

        customer_debt_dict = CuentaEnvaseCliente.objects.filter(tipo_envase=container, saldo_envases__gt=0).aggregate(Sum('saldo_envases'))
        customer_debt: int = customer_debt_dict['saldo_envases__sum'] or 0

        in_full_dict = RecepcionDetalleLleno.objects.filter(producto__tipo_envase_requerido=container, recepcion__estado='SELLADA').aggregate(Sum('cantidad_real'))
        in_full: int = in_full_dict['cantidad_real__sum'] or 0
        
        in_returns_dict = RetornoEnvaseDetalle.objects.filter(tipo_envase=container, liquidacion__estado='SELLADA').aggregate(Sum('cantidad'))
        in_returns: int = in_returns_dict['cantidad__sum'] or 0
        
        out_sales_dict = VentaDetalle.objects.filter(producto__tipo_envase_requerido=container, liquidacion__estado='SELLADA').aggregate(Sum('cantidad'))
        out_sales: int = out_sales_dict['cantidad__sum'] or 0
        
        out_empty_dict = RecepcionDetalleVacio.objects.filter(tipo_envase=container, recepcion__estado='SELLADA').aggregate(Sum('cantidad_real'))
        out_empty: int = out_empty_dict['cantidad_real__sum'] or 0

        physical_inventory: int = (in_full + in_returns) - (out_sales + out_empty)

        justified_containers: int = physical_inventory + customer_debt
        discrepancy: int = plant_debt - justified_containers

        lost_money: int = discrepancy * container.valor_reposicion if discrepancy > 0 else 0

        container_data.append({
            'name': container.nombre,
            'plant_debt': plant_debt,
            'customer_debt': customer_debt,
            'physical_inventory': physical_inventory,
            'discrepancy': discrepancy,
            'lost_money': lost_money
        })

    hoy = timezone.now()
    mes_actual: int = hoy.month
    ano_actual: int = hoy.year

    chofer_stats: List[Dict[str, Any]] = []
    choferes = Chofer.objects.all()

    for chofer in choferes:
        ventas_mes = VentaDetalle.objects.filter(
            liquidacion__hoja_ruta__chofer=chofer,
            liquidacion__hoja_ruta__fecha__year=ano_actual,
            liquidacion__hoja_ruta__fecha__month=mes_actual,
            liquidacion__estado='SELLADA'
        )
        
        total_kilos: float = 0.0
        for venta in ventas_mes:
            total_kilos += float(venta.cantidad) * float(venta.producto.tipo_envase_requerido.kilos)
            
        if total_kilos > 0:
            chofer_stats.append({
                'nombre': chofer.nombre,
                'kilos': total_kilos
            })

    chofer_stats = sorted(chofer_stats, key=lambda x: x['kilos'], reverse=True)

    context: Dict[str, Any] = {
        'container_data': container_data,
        'chofer_stats': chofer_stats,
        'nombre_mes': MESES_ESPANOL.get(mes_actual, str(mes_actual)),
        'ano_actual': ano_actual
    }

    return render(request, 'admin/operaciones/dashboard.html', context)