# InventarioPro · Sistema de gestión de inventarios con costeo PEPS/UEPS

Aplicación local de inventario hecha con **Python, Streamlit y SQLite**. Está
pensada para cualquier giro: calzado, ferretería, papelería, refaccionaria,
aluminio, abarrotes o cualquier otro negocio. El nombre del negocio, el tipo,
la moneda y las etiquetas de los campos se editan desde la propia aplicación.

## Funcionalidades

- CRUD de productos con búsqueda y filtros por categoría y estado.
- Campos adaptables: SKU, nombre, categoría, variante/presentación, unidad,
  costo, precio, stock y stock mínimo.
- Entradas y salidas de inventario con actualización automática del stock.
- Bloqueo de salidas mayores a las existencias disponibles.
- **Costeo PEPS (FIFO) o UEPS (LIFO)** elegible desde Configuración.
- **Capas de costo por lote**: cada compra crea una capa con su cantidad y costo.
- **Tarjetas de almacén (kardex)** por producto, con entradas, salidas, saldos,
  costo de ventas, margen y detalle de las capas consumidas.
- **Costo de ventas y margen bruto** calculados automáticamente en cada salida.
- Reconstrucción histórica al cambiar de método de costeo, sin alterar cantidades.
- Alertas para productos con stock igual o inferior al mínimo.
- Panel con valor por capas, valor potencial de venta, margen y actividad reciente.
- Reporte general Excel con 5 hojas: Resumen, Inventario, Alertas, Movimientos y
  Por categoría.
- Exportación Excel individual de cada tarjeta de almacén, incluyendo capas
  vigentes y consumos por salida.
- Bitácora de movimientos con fecha, referencia, nota, stock anterior y resultante.
- Eliminación segura: si un producto tiene historial se archiva para no perder
  trazabilidad; si no tiene movimientos se elimina definitivamente.
- Configuración persistente guardada en SQLite.
- Copia de seguridad descargable de toda la base de datos.
- Validación de precios, cantidades, SKU duplicados y errores de negocio.

## Stack

| Componente | Tecnología |
|---|---|
| Lenguaje | Python 3.11+ (probado con 3.14.7) |
| Interfaz | Streamlit 1.67.0 |
| Base de datos | SQLite (módulo `sqlite3` de la biblioteca estándar) |
| Excel | openpyxl 3.1.5 + pandas 3.1.1 |
| Pruebas | pytest 9.2.0 |

## Publicar en Streamlit Community Cloud

Sube los archivos descomprimidos a la raíz del repositorio de GitHub.
En Streamlit Community Cloud, selecciona Create app, el repositorio, su rama
y `app.py` como archivo principal. Usa Python 3.12. Los módulos incluidos
funcionan sin una clave de DeepSeek.

Al iniciar, la app crea una base SQLite vacía en `data/inventario.db`.
El almacenamiento local de Community Cloud es temporal. Usa datos de prueba
en este despliegue. Para operación continua, usa un volumen persistente con
`INVENTORY_DB_PATH` en un servidor propio o adapta la app a una base externa.
Conserva tu archivo original y utiliza la descarga de respaldos de la app.

## Instalación paso a paso desde cero

### macOS / Linux

```bash
cd "ruta/a/GESTIÓN DE INVENTARIO"

# 1. Crear el entorno virtual con Python 3.11 o superior.
#    Si no tienes el comando python3.11, usa python3.
python3.11 -m venv .venv

# 2. Activar el entorno virtual.
source .venv/bin/activate

# 3. Actualizar pip e instalar dependencias.
python -m pip install --upgrade pip
python -m pip install -r requirements.txt

# 4. Ejecutar la aplicación.
python -m streamlit run app.py
```

Para detener el servidor, presiona `Ctrl + C` en la terminal.

### Windows (PowerShell)

```powershell
cd "C:\ruta\a\GESTIÓN DE INVENTARIO"

py -3.11 -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
python -m streamlit run app.py
```

Si PowerShell bloquea la activación, ejecuta una vez:

```powershell
Set-ExecutionPolicy -Scope CurrentUser RemoteSigned
```

### Instalar también las herramientas de prueba

```bash
source .venv/bin/activate
python -m pip install -r requirements-dev.txt
```

## Uso rápido

1. Abre la pestaña **Configuración** y cambia el nombre y el tipo de negocio,
   la moneda, las etiquetas y el **método de costeo**.
   - **PEPS/FIFO**: las ventas consumen primero los lotes más antiguos.
   - **UEPS/LIFO**: las ventas consumen primero los lotes más recientes.
   - Ejemplos de etiquetas:
     - Calzado: categoría `Línea`, variante `Talla`, unidad `par`.
     - Ferretería: categoría `Departamento`, variante `Medida`, unidad `pza`.
     - Aluminio: categoría `Línea`, variante `Calibre`, unidad `metro`.
2. En **Productos**, pulsa **Agregar producto** y registra tu primer artículo.
   Si indicas stock inicial, se crea automáticamente un movimiento de entrada
   con referencia `INICIAL` y su primera capa de costo.
3. En **Movimientos**, elige el producto, el tipo (entrada o salida), la cantidad,
   el precio y una referencia. El stock, el costo de ventas y el margen se
   actualizan al instante.
4. En **Kardex**, selecciona un producto y un periodo para ver su tarjeta de
   almacén, las capas vigentes y el detalle de capas consumidas en cada salida.
   También puedes descargar la tarjeta en Excel.
5. Revisa las alertas en el **Panel** o en la barra lateral.
6. En **Reportes**, elige el periodo y genera el libro Excel general.
7. En **Configuración**, descarga una copia de seguridad cuando lo necesites.

### Ejemplo de productos por giro

| Giro | SKU | Producto | Variante | Unidad |
|---|---|---|---|---|
| Calzado | CAL-027-NEG | Zapato casual | Talla 27 / Negro | par |
| Ferretería | TOR-0254 | Tornillo hexagonal | 1/4 x 2 pulg | pza |
| Papelería | CUA-100 | Cuaderno profesional | 100 hojas / Rayado | pza |
| Refaccionaria | FIL-001 | Filtro de aceite | Corolla 2015-2020 | pza |
| Aluminio | ALU-060 | Perfil rectangular | 6 m / Calibre 20 | metro |

## Costeo PEPS/UEPS y tarjetas de almacén

Cada **entrada** crea una capa o lote con:

- Cantidad recibida.
- Costo unitario de compra.
- Fecha y movimiento de origen.
- Cantidad disponible después de las ventas.

Cada **salida** consume una o varias capas según el método elegido. El sistema
guarda el detalle exacto de los lotes consumidos, el costo de ventas y el margen.
La tarjeta de almacén presenta columnas de entrada, salida y saldo, igual que un
kardex contable:

```text
Fecha | Tipo | Referencia | Entrada | Costo unit. | Total
      | Salida | Costo unit. | Total | Saldo cantidad
      | Costo unit. saldo | Saldo total
```

### Ejemplo comparativo

Compra inicial: **10 unidades a $100**. Compra posterior: **10 unidades a $200**.
Venta: **15 unidades a $300**.

| Método | Costo de ventas | Inventario restante | Margen bruto |
|---|---:|---:|---:|
| PEPS/FIFO | 10×$100 + 5×$200 = **$2,000** | 5×$200 = **$1,000** | **$2,500** |
| UEPS/LIFO | 10×$200 + 5×$100 = **$2,500** | 5×$100 = **$500** | **$2,000** |

Al cambiar de método desde **Configuración**, el sistema reconstruye todas las
capas y recalcula el costo de ventas histórico para que el kardex, el inventario
y los reportes queden consistentes. El stock físico no se modifica.

## Reglas de negocio implementadas

- Los importes se guardan en **centavos** y las cantidades en **milésimas**, para
  evitar errores de redondeo con números flotantes.
- Los totales de costo por capa se conservan en milésimas de centavo para que el
  kardex no acumule diferencias de redondeo.
- Costo y precio de venta deben ser mayores que cero.
- Las cantidades de movimiento deben ser mayores que cero; el stock inicial y
  el mínimo pueden ser cero.
- Se admiten hasta 2 decimales en importes y 3 en cantidades.
- Una salida nunca puede dejar el stock en negativo.
- Si el producto tiene historial, **Eliminar** lo archiva. Puedes restaurarlo
  desde la sección de productos archivados.
- El stock no se edita escribiendo directamente en el producto: cambia solo por
  movimientos, lo que mantiene una bitácora confiable.
- El costo de un producto con existencias se calcula con sus capas vigentes y no
  se edita manualmente. Para modificarlo, registra una compra o deja el stock en cero.
- El precio de compra de cada entrada se usa para crear su capa; no se mezcla con
  el costo de las capas anteriores.

## Reportes Excel

El reporte general contiene:

1. **Resumen**: indicadores, método de costeo, ventas, costo de ventas, margen y periodo.
2. **Inventario**: costo promedio, precio, stock, valor exacto por capas y estado.
3. **Alertas**: productos en o bajo el mínimo y costo estimado de reposición.
4. **Movimientos**: bitácora con costo unitario, costo total y margen por movimiento.
5. **Por categoría**: valoración y margen agrupados.

Además, cada tarjeta de almacén se puede exportar desde la pestaña **Kardex**.
Ese archivo incluye dos hojas: **Kardex** y **Capas y consumos**.

Los reportes tienen encabezados fijos, filtros, formatos de moneda y cantidad,
colores por estado, totales y configuración de impresión horizontal.

## Estructura del proyecto

```text
GESTIÓN DE INVENTARIO/
├── app.py                  # Interfaz Streamlit
├── database.py             # Conexión, esquema, migraciones y transacciones
├── models.py               # Entidades, costeo, configuración y validaciones
├── costing.py              # Motor de capas PEPS/UEPS y reconstrucción histórica
├── repositories.py         # Consultas SQL (productos, movimientos, ajustes)
├── services.py             # Reglas de negocio, kardex y operaciones atómicas
├── formatting.py           # Formatos de moneda, cantidad y fechas
├── reports.py              # Reportes generales y tarjetas de almacén en Excel
├── requirements.txt        # Dependencias de ejecución
├── requirements-dev.txt    # Dependencias de pruebas
├── pytest.ini
├── tests/
│   ├── test_inventory.py
│   └── test_reports.py
├── .streamlit/
│   └── config.toml         # Tema visual y configuración de Streamlit
├── data/
│   └── inventario.db       # Se crea automáticamente al iniciar
├── .venv/                  # Entorno virtual local (no portable)
└── README.md
```

## Base de datos y respaldo

La base se crea automáticamente en:

```text
data/inventario.db
```

También puedes usar otra ubicación con la variable de entorno
`INVENTORY_DB_PATH`:

```bash
INVENTORY_DB_PATH="$HOME/Documents/inventario.db" python -m streamlit run app.py
```

La pestaña **Configuración → Datos y respaldo** permite descargar una copia
consistente de la base, incluso con la aplicación en uso. No borres la carpeta
`data/` si quieres conservar el inventario.

La base incluye una migración automática desde la versión anterior. Al iniciar,
si detecta un esquema antiguo, agrega las columnas y tablas de capas de costo y
reconstruye el kardex con los movimientos existentes. Aun así, haz una copia de
seguridad antes de actualizar una base con datos reales.

Para empezar de cero en un entorno de pruebas, detén la aplicación, respalda y
elimina `data/inventario.db`; al iniciar de nuevo se creará vacía. **No hagas
esto si necesitas conservar los datos.**

## Publicación en GitHub y Streamlit Cloud

Sube solo el código y los archivos de configuración del proyecto. El archivo
`.gitignore` ya excluye:

- `.venv/` (entorno virtual local, cientos de MB).
- `data/inventario.db` y sus respaldos (datos locales del negocio).
- Cachés de Python y pytest.
- Archivos Excel generados.
- `.streamlit/secrets.toml`, `.env` y llaves privadas.

El repositorio debe contener `app.py`, `requirements.txt`, `.streamlit/config.toml`,
los módulos `.py`, `README.md`, `tests/` y `data/.gitkeep`.

> **Importante para Streamlit Community Cloud:** el sistema de archivos de la
> nube es efímero. La base SQLite se crea vacía al desplegar y puede perderse al
> reiniciar o redesplegar la app. Para un inventario de producción se necesita
> una base persistente externa (PostgreSQL, Neon, Supabase u otra) y adaptar la
> capa de datos. Además, esta app no incluye autenticación: la URL pública
> permite consultar y modificar el inventario.

## Pruebas

```bash
source .venv/bin/activate
python -m pip install -r requirements-dev.txt
python -m pytest
```

Resultado esperado: **32 pruebas aprobadas**. Las pruebas cubren validaciones,
entradas, salidas, sobreventa, capas PEPS/UEPS, cambio de método, costos históricos,
kardex, alertas, archivado/restauración, migración desde la versión anterior,
configuración, respaldo, reportes Excel y arranque de la interfaz.

## Solución de problemas

| Problema | Solución |
|---|---|
| `ModuleNotFoundError: streamlit` | Activa el entorno virtual e instala `requirements.txt`. |
| El puerto 8501 está ocupado | `python -m streamlit run app.py --server.port 8502` |
| Base de datos bloqueada | Cierra otras instancias de la aplicación o espera unos segundos. |
| No aparecen cambios en el navegador | Recarga la página; Streamlit vuelve a ejecutar la app. |
| Error de permisos al crear `data/` | Verifica permisos de escritura en la carpeta del proyecto. |
| Quiero mover el proyecto | Copia todo excepto `.venv/`, recrea el entorno virtual y conserva `data/inventario.db`. |

## Alcance

Esta entrega está diseñada para ejecución local o en una red de confianza. No
incluye autenticación de usuarios; si necesitas publicarla en internet, agrega
una capa de autenticación y un servidor con HTTPS.
