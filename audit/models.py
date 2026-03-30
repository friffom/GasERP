from django.db import models
from django.conf import settings
from audit.middleware import get_current_request

def get_client_ip(request) -> str:
    x_forwarded_for = request.META.get('HTTP_X_FORWARDED_FOR')
    if x_forwarded_for:
        ip = x_forwarded_for.split(',')[0]
    else:
        ip = request.META.get('REMOTE_ADDR')
    return ip or "0.0.0.0"

class LogAuditoria(models.Model):
    ACCIONES = [
        ('CREATE', 'Creación'),
        ('UPDATE', 'Modificación'),
        ('DELETE', 'Eliminación'),
    ]

    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True)
    fecha_hora = models.DateTimeField(auto_now_add=True)
    accion = models.CharField(max_length=10, choices=ACCIONES)
    ip_origen = models.GenericIPAddressField(null=True, blank=True)
    
    modelo_afectado = models.CharField(max_length=100)
    registro_id = models.CharField(max_length=255)
    
    # Soporte nativo para JSON en MySQL 8.0+ / PostgreSQL / SQLite
    datos_anteriores = models.JSONField(null=True, blank=True)
    datos_nuevos = models.JSONField(null=True, blank=True)

    def save(self, *args, **kwargs) -> None:
        if not self.pk: 
            request = get_current_request()
            if request:
                if request.user.is_authenticated:
                    self.usuario = request.user
                self.ip_origen = get_client_ip(request)
        super().save(*args, **kwargs)

    def __str__(self) -> str:
        usr = self.usuario.username if self.usuario else "Sistema/Script"
        return f"{self.fecha_hora.strftime('%d/%m/%Y %H:%M:%S')} - {usr} - {self.accion} en {self.modelo_afectado} #{self.registro_id}"

    class Meta:
        verbose_name_plural = "Logs de Auditoría"
        ordering = ['-fecha_hora']
