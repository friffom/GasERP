# GasERP - Sistema Logístico y Operativo

**GasERP** es un ERP irrompible diseñado para la logística de gas, flujo de caja, cuadratura de camiones y auditoría de planta, garantizando un uptime del **99.9%**.

## 🚀 Tecnologías

* **Backend:** Python 3.12+, Django 5+
* **Base de Datos:** MySQL 8.0+ (InnoDB)
* **Caché y Sesiones:** Redis
* **Frontend:** Django Admin + Jazzmin (Tema Litera, Diseño Poka-Yoke)
* **Infraestructura:** Docker Compose (local) / Kubernetes (producción)

## 🏗 Arquitectura de Aplicaciones

El sistema se compone de los siguientes módulos Core:

* `operaciones/`: HojaDeRuta, Liquidacion, Camion, Chofer, RecepcionPlanta, Proveedor.
* `inventario/`: ArqueoInventario, MovimientoStock, AlertaStockBajo.
* `finanzas/`: Cliente, CuentaCorriente, EventoFinanciero, Cobranza.
* `tesoreria/`: TurnoCaja, ConceptoMovimiento, ArqueoCaja.
* `audit/`: LogAuditoria, CambioRegistro, SessionLog (Quién, qué, cuándo, desde dónde).
* `reports/`: ReportBuilder, ExportPDF, DashboardMetrics.

## 🛡️ Estándares y Seguridad

* **Concurrencia Segura:** Uso de `select_for_update()` en transacciones críticas.
* **Trazabilidad Total:** Registro inmutable en `LogAuditoria` de cada cambio operativo.
* **Seguridad y Permisos:** Uso de `django-guardian` para control de acceso a nivel de objeto.
* **Consistencia:** Operaciones atómicas con `@transaction.atomic`.

## 🛠 Instalación Local (Desarrollo)

1. Clonar el repositorio.
2. Copiar `.env.example` a `.env` y configurar credenciales.
3. Levantar servicios (MySQL, Redis, App) con Docker Compose:
   ```bash
   docker-compose up -d --build
   ```
4. Ejecutar migraciones:
   ```bash
   docker-compose exec web python manage.py migrate
   ```
5. Crear superusuario:
   ```bash
   docker-compose exec web python manage.py createsuperuser
   ```

## 🧪 Testing

Todos los tests unitarios y de integración están construidos utilizando la batería estándar de Django. Se requiere una cobertura mínima de 80% en `operaciones/` y 90% en `finanzas/`.

```bash
docker-compose exec web python manage.py test
```
