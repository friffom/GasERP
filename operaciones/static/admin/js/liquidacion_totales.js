(function ($) {
    $(document).ready(function () {
        var bannerHtml = '<div id="cuadratura-banner" style="position: sticky; top: 0; z-index: 999; padding: 15px; margin-bottom: 20px; text-align: center; font-size: 18px; font-weight: bold; border-radius: 5px; box-shadow: 0 4px 6px rgba(0,0,0,0.1);">Cargando Totales en Vivo...</div>';
        $('#liquidacion_form').prepend(bannerHtml);

        function calcularTotales() {
            var totalGas = 0;
            var totalPagos = 0;

            $('tr.dynamic-ventas, tr.form-row.has_original').each(function () {
                if ($(this).find('input[id$="-DELETE"]').is(':checked')) return;
                var prefix = $(this).attr('id');
                if (!prefix || !prefix.includes('ventas')) return;

                var qty = parseFloat($(this).find('input[name$="-cantidad"]').val()) || 0;
                var precio = parseFloat($(this).find('input[name$="-precio_unitario_cobrado"]').val()) || 0;
                totalGas += (qty * precio);
            });

            $('tr.dynamic-pagos, tr.form-row.has_original').each(function () {
                if ($(this).find('input[id$="-DELETE"]').is(':checked')) return;
                var prefix = $(this).attr('id');
                if (!prefix || !prefix.includes('pagos')) return;

                var monto = parseFloat($(this).find('input[name$="-monto"]').val()) || 0;
                totalPagos += monto;
            });

            var diferencia = totalGas - totalPagos;
            var banner = $('#cuadratura-banner');

            if (diferencia === 0 && totalGas > 0) {
                banner.css({ 'background-color': '#d4edda', 'color': '#155724', 'border': '1px solid #c3e6cb' });
                banner.html('✅ CUADRATURA PERFECTA DE DINERO: Venta de Gas $' + totalGas.toLocaleString('es-CL') + ' | Recaudado $' + totalPagos.toLocaleString('es-CL'));
            } else if (totalGas === 0 && totalPagos === 0) {
                banner.css({ 'background-color': '#f8f9fa', 'color': '#6c757d', 'border': '1px solid #dee2e6' });
                banner.html('ℹ️ INGRESA MONTOS PARA CALCULAR');
            } else if (diferencia > 0) {
                banner.css({ 'background-color': '#f8d7da', 'color': '#721c24', 'border': '1px solid #f5c6cb' });
                banner.html('❌ FALTAN $' + diferencia.toLocaleString('es-CL') + ' EN CAJA (Venta: $' + totalGas.toLocaleString('es-CL') + ' | Cobrado: $' + totalPagos.toLocaleString('es-CL') + ')');
            } else {
                banner.css({ 'background-color': '#cce5ff', 'color': '#004085', 'border': '1px solid #b8daff' });
                banner.html('🔵 SOBRAN $' + Math.abs(diferencia).toLocaleString('es-CL') + ' EN CAJA (Venta: $' + totalGas.toLocaleString('es-CL') + ' | Cobrado: $' + totalPagos.toLocaleString('es-CL') + ')');
            }
        }

        calcularTotales();

        $('#liquidacion_form').on('keyup change', 'input[name$="-cantidad"], input[name$="-precio_unitario_cobrado"], input[name$="-monto"], input[id$="-DELETE"]', function () {
            calcularTotales();
        });

        $(document).on('formset:added formset:removed', function () {
            calcularTotales();
        });
    });
})(django.jQuery);
