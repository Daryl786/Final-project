# Bitácora de Desarrollo y Decisiones Técnicas

**Equipo:**   C.M.R Systems (Code, Method & Results)
**Proyecto:** Sistema inteligente de gestión de consultas 

## Integrantes y acuerdos de trabajo
- Integrantes: Catherine Ohaco, Martín García, Romina Gilarde.
- Dinámica de trabajo simultáneo: Todo el equipo trabajó de forma conjunta y en simultáneo a lo largo del desarrollo, analizando requerimientos, tomando decisiones técnicas y validando pruebas en equipo.
- Comunicación y revisión continua por Discord: Ante cualquier ajuste, corrección de errores o modificación en el código o en el flujo de n8n, los cambios y evidencias se compartían por Discord para ser chequeados y aprobados por todos los integrantes antes de consolidar cada versión.
---

## Sesión 1 — Análisis del problema y alcance del sistema
* **Fecha:** 02/12/2026  
* **Participantes:** Catherine Ohaco, Martin García, Romina Gilarde 

### ¿Qué hicimos?
* Revisamos la documentación base del proyecto (`especificacion_tecnica.md`, `http_client.py` y `knowledge_base.md`) para delimitar las responsabilidades de cada componente.
* Acordamos mantener el procesamiento por lotes desde la carpeta `inbox/` hacia `data/state.json`, evitando desarrollar interfaces gráficas o chats que quedan fuera del alcance del proyecto.
* Definimos la política de estados del equipo: responder únicamente cuando la información figura de forma explícita en `knowledge_base.md` (`resolved`) y derivar a revisión humana (`needs_review`) cualquier consulta ambigua, excepcional o fuera de alcance, reservando `error` solo para fallos técnicos de ejecución en Python.

### Problemas detectados y decisiones tomadas
* **Separación entre categoría y fuentes:** Detectamos que una consulta puede pertenecer a `horarios` o `fuera_de_alcance`, pero esas etiquetas no existen como secciones propias en `knowledge_base.md`. Decidimos validar por separado el conjunto cerrado de 7 categorías (`VALID_CATEGORIES`) y el de 5 fuentes documentales (`VALID_SOURCES`).

---

## Sesión 2 — Diseño del flujo e implementación de `processor.py`
* **Fecha:** 03/12/2026  
* **Participantes:** Catherine Ohaco, Martín García, Romina Gilarde

### ¿Qué hicimos?
* Diseñamos e implementamos el script principal `processor.py` junto con la plantilla `config.example.json`.
* Establecimos un orden de ejecución preventivo (*fail-fast*): el programa lee primero la configuración y carga `data/state.json` antes de acceder a la carpeta `inbox/`.

### Decisiones técnicas y ajustes realizados
1. **Validación temprana del estado:** Decidimos cargar `data/state.json` al inicio para detectar de inmediato si el archivo está corrupto y detener la ejecución sin sobrescribirlo, evitando pérdida de historial. Además, verificamos el identificador (`file_path.stem`) en memoria antes de abrir cada archivo `.txt` para no realizar lecturas de disco innecesarias sobre consultas ya finalizadas.
2. **Portabilidad entre equipos:** Como el proyecto debe ejecutarse en cualquier computadora sin importar la ruta de descarga, anclamos las rutas relativas a la ubicación real del script mediante `Path(__file__).resolve().parent` (`BASE_DIR`) y configuramos `config.example.json` como respaldo automático si aún no existe `config.json`.
3. **Persistencia segura e incremental:** Implementamos guardado tras cada consulta usando un archivo temporal (`.tmp`) y `os.replace()` para evitar que un corte de red o de energía corrompa `data/state.json` a mitad de un lote.
4. **Resiliencia ante archivos mal codificados y operatividad:** Añadimos captura explícita de `UnicodeDecodeError` para que un archivo `.txt` guardado fuera de UTF-8 se registre como `error` sin detener el resto del lote. Incorporamos también argumentos opcionales por consola (`--inbox` y `--retry-all`), un resumen estadístico final y un archivo de registro independiente (`logs/processor.log`) para no alterar el contrato estricto de 6 claves en `data/state.json`.

---

## Sesión 3 — Armado del flujo en n8n y sanitización de respuestas
* **Fecha:** 04/12/2026  
* **Participantes:** Catherine Ohaco, Martín García, Romina Gilarde 

### ¿Qué hicimos?
* Construimos el flujo en n8n conectando el disparador `Webhook` (POST), la lectura de `knowledge_base.md`, la llamada al modelo Gemini y la respuesta mediante `Respond to Webhook`.
* Redactamos las instrucciones del modelo restringiendo sus respuestas exclusivamente al contenido de la base de conocimiento.

### Problemas detectados y decisiones tomadas
* **Inconsistencias de formato en la salida del modelo:** Durante las primeras pruebas notamos que el modelo podía devolver cadenas vacías (`""`) en lugar de `null`, repetir secciones en `sources` o incluir bloques Markdown alrededor del JSON. Decidimos intercalar un nodo `Code` antes de responder al webhook para limpiar el texto, eliminar duplicados en `sources` y garantizar que `reason` (en `resolved`) y `answer` (en `needs_review`) sean estrictamente `null`.

---

## Sesión 4 — Pruebas técnicas, validación de casos y ajustes
* **Fecha:** 07/12/2026  
* **Participantes:** Catherine Ohaco, Martín García, Romina Gilarde
  
### ¿Qué hicimos?
* Ejecutamos pruebas técnicas sobre escenarios críticos: n8n detenido (fallo de conexión), archivo `.txt` vacío, archivo de estado corrupto y reejecución sobre consultas ya procesadas.
* Corrimos los 12 casos públicos y los 3 casos adicionales definidos por el equipo, documentando los resultados en `docs/pruebas.md`.

### Decisiones tomadas tras las pruebas
* Verificamos que al reejecutar `python processor.py` con el mismo `inbox/`, el sistema omite las consultas en estado `resolved` y `needs_review` y reintenta únicamente las que habían quedado en `error`, sin generar bucles infinitos.

---

 ## Sesión 5 — Modificaciónes y prueba 1
Fecha: 09/12/2026
Participantes: Catherine Ohaco, Martín García, Romina Gilarde

### ¿Qué hicimos?
Optimización del procesamiento mediante envío de consultas en lote (Batching)
• Objetivo / Incidencia: El procesamiento secuencial (consulta por consulta) generaba tiempos de ejecución elevados debido a la latencia de múltiples llamadas individuales al webhook y a la API del modelo de lenguaje.

### Decisiones tomadas tras las pruebas
Se configuró el envío y procesamiento de consultas en lotes (batch), permitiendo agrupar múltiples solicitudes en una misma ejecución para reducir la sobrecarga de red, optimizar el tiempo total de respuesta del sistema y mantener el control consolidado de resultados (resueltas, a revisión y errores).

## Registro de uso de herramientas de apoyo (IA)
El diseño de la arquitectura, las decisiones de flujo, la validación de contratos y las pruebas fueron definidos y ejecutados por el equipo. El uso de herramientas de IA se limitó puntualmente a consultas de sintaxis en Python (manejo de `pathlib` y `argparse`) y revisión de estilo de la documentación. Todo el código incorporado fue revisado línea por línea, adaptado a `especificacion_tecnica.md` y validado mediante pruebas locales por los integrantes del grupo.

## Sesión 6 — Concurrencia controlada, ajuste del prompt y validación estricta de contrato
Fecha: 11/12/2026 - 14/12/2026
Participantes: Catherine Ohaco, Martín García, Romina Gilarde
### ¿Qué hicimos?
Incorporamos ejecución concurrente controlada en processor.py mediante sub-lotes (TAMANO_LOTE = 5) y ThreadPoolExecutor (MAX_HILOS = 3), además de normalización de espacios en las respuestas recibidas.
Endurecimos la validación en validar_respuesta_item() incorporando conjuntos cerrados para las 7 categorías (CATEGORIAS_VALIDAS) y las 5 fuentes documentales sin duplicados (FUENTES_VALIDAS), y exigiendo que answer sea estrictamente null cuando status es needs_review.
Ajustamos el prompt en el nodo Message a model de n8n (Gemini models/gemini-3.5-flash-lite) aplicando la Regla de Todo o Nada y ampliamos la batería de pruebas a 16 archivos (incluyendo prueba de prompt injection en consulta_015 y archivo vacío en consulta_016).
### Decisiones tomadas tras las pruebas
Alineación total con especificacion_tecnica.md: Corregimos el contrato de salida para que needs_review devuelva answer en null en lugar de cadena vacía y prohibimos respuestas parciales en consultas mixtas.
Verificación final: Re-ejecutamos el lote completo de 16 consultas en sub-lotes paralelos, obteniendo 11 resolved, 4 needs_review (con answer: null) y 1 error controlado localmente por archivo vacío, actualizando bitacora.md, diseno.md y pruebas.md.
