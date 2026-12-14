
# Diseño de la solución

Equipo: C.M.R Systems (Code, Method & Results)
Integrantes: Catherin Ohaco, Martín García, Romina Gilarde

## Problema y alcance

El prototipo automatiza la clasificación, validación y redacción de borradores de respuesta para consultas administrativas recibidas como archivos de texto (.txt en la carpeta inbox/), fundamentando cada respuesta exclusivamente en una base de conocimiento controlada (knowledge_base.md) de la institución ficticia Centro Horizonte.
• Qué resuelve:
	• Procesa lotes de consultas de forma automatizada, concurrente e idempotente.
	• Clasifica cada consulta por categoría temática, determina si puede responderse con certeza (resolved) o si requiere intervención humana (needs_review), cita las secciones documentales utilizadas y persiste el historial en estado.json.
• Límites del prototipo:
	• No envía correos electrónicos directamente al usuario final; genera borradores auditables listos para revisión o despacho.
	• No responde consultas cuya información no esté respaldada explícitamente en knowledge_base.md (las deriva a revisión humana).
	• Depende de la disponibilidad del contenedor local de n8n y de las cuotas de la API de Google Gemini.

## Recorrido de una consulta

```text
+-----------------------------------------------------------------------+

| 1. ENTRADA (inbox/*.txt)                                              |
|    Archivos de consulta en texto plano ubicados en la carpeta inbox/  |
+-----------------------------------------------------------------------+
                                    |
                                    v
+-----------------------------------------------------------------------+

| 2. ORQUESTADOR LOCAL (processor.py)                                   |
|    - Valida config.json y carga estado.json (Fail-Fast si hay error)  |
|    - Omite consultas ya finalizadas (Idempotencia)                    |
|    - Agrupa pendientes en sub-lotes (TAMANO_LOTE = 5)                 |
+-----------------------------------------------------------------------+
                                    |
                                    |  HTTP POST concurrente
                                    |  (ThreadPoolExecutor, MAX_HILOS = 3)
                                    v
+-----------------------------------------------------------------------+

| 3. FLUJO DE INTEGRACION (n8n - Webhook)                               |
|    - Recibe el sub-lote de consultas via POST                         |
|    - Lee knowledge_base.md desde /files/knowledge/                    |
|    - Construye el prompt con la Regla de Todo o Nada                  |
+-----------------------------------------------------------------------+
                                    |
                                    v
+-----------------------------------------------------------------------+

| 4. MODELO DE LENGUAJE (Google Gemini - gemini-3.5-flash-lite)         |
|    - Contrasta cada consulta contra knowledge_base.md                 |
|    - Clasifica en resolved o needs_review y redacta borrador          |
+-----------------------------------------------------------------------+
                                    |
                                    v
+-----------------------------------------------------------------------+

| 5. SANITIZACION EN N8N (Nodo Procesar JSON Python)                    |
|    - Limpia formato de salida (retryOnFail activado)                  |
|    - Devuelve JSON consolidado {"resultados": [...]} al Webhook       |
+-----------------------------------------------------------------------+
                                    |
                                    v
+-----------------------------------------------------------------------+

| 6. VALIDACION Y PERSISTENCIA (processor.py -> estado.json)            |
|    - Verifica contrato estricto en validar_respuesta_item()           |
|    - Normaliza espacios y guarda resultados con fecha UTC             |
+-----------------------------------------------------------------------+
```
## Responsabilidades por componente

• Python (processor.py): Orquestación local determinista. Lee config.json, aplica control preventivo (Fail-Fast si estado.json está corrupto), omite consultas ya finalizadas (idempotencia), divide pendientes en sub-lotes de 5, gestiona concurrencia controlada (máximo 3 hilos), valida estrictamente el contrato JSON recibido y persiste resultados con marcas de tiempo UTC.
• n8n: Orquestación del flujo de integración. Expone el webhook POST, lee el archivo knowledge_base.md desde /files/knowledge/, ejecuta el nodo Message a model con las reglas de negocio, sanitiza el JSON en un nodo Python intermedio con reintento automático y devuelve la respuesta consolidada.
• Google Gemini (models/gemini-3.5-flash-lite): Motor de lenguaje encargado de contrastar cada consulta contra knowledge_base.md, asignar categoría, redactar el borrador de correo formal o justificar la derivación humana (needs_review) e identificar las fuentes exactas.

## Decisiones

• Estado y clasificación (resolved, needs_review, error):
	• resolved: Todas las preguntas de la consulta tienen respaldo explícito en knowledge_base.md; incluye answer redactado con plantilla formal, sources no vacío y reason en null.
	• needs_review: La consulta es ambigua, carece de respaldo documental o es una consulta mixta donde al menos un punto está fuera de alcance (Regla de Todo o Nada); exige reason explicando el motivo y deja answer vacío ("") para evitar alucinaciones.
	• error: Reservado exclusivamente para fallos técnicos (archivo .txt vacío o con codificación inválida, error de red HTTP, timeout o respuesta JSON que incumple el contrato).
	• Alternativa descartada: Clasificar preguntas fuera de dominio como error o permitir respuestas parciales en resolved. Se descartó para separar fallos de infraestructura de derivaciones de negocio y evitar respuestas incompletas al usuario.
• Fundamentación y validación de contrato:
	• En validar_respuesta_item() se verifica la existencia de todas las claves obligatorias (id, category, status, answer, reason, sources), coincidencia de ID, tipos de datos válidos y coherencia cruzada entre status, answer y reason, además de normalizar espacios en el texto.
• Persistencia e idempotencia:
	• Se mantiene estado.json indexado por identificador de archivo (archivo.stem) con timestamp UTC (updated_at).
	• En ejecuciones posteriores, las consultas en estado resolved o needs_review se omiten (omitidas += 1) para ahorrar tokens y tiempo de red, mientras que las marcadas como error se reintentan automáticamente.
• Manejo de errores y concurrencia:
	• Fail-Fast en estado: Si estado.json contiene JSON corrupto, el script detiene la ejecución con sys.exit(1) para evitar sobrescribir el historial previo con un diccionario vacío.
	• Aislamiento de fallos: Un error de lectura en un archivo o un fallo HTTP en un sub-lote registra únicamente los IDs afectados como error, permitiendo que los demás hilos continúen.
	• Sub-lotes e hilos (TAMANO_LOTE = 5, MAX_HILOS = 3): Limita el tráfico a un máximo de 15 consultas simultáneas en vuelo, reduciendo drásticamente la latencia frente al envío secuencial sin saturar el webhook local ni exceder límites de cuota de la API.

## Organización del trabajo
*   Dinámica de trabajo simultáneo del equipo C.M.R Systems:
    *   Catherin Ohaco, Martín García y Romina Gilarde trabajamos juntos en simultáneo a lo largo de las distintas etapas del proyecto, analizando problemas, tomando decisiones técnicas y probando el sistema en conjunto.
*   Comunicación y revisión continua por Discord:
    *   Cada vez que un integrante realizaba un ajuste, corregía un error o modificaba el código o el flujo de n8n, compartía los cambios y evidencias por Discord para que todo el equipo los revisara, probara en sus entornos y aprobara antes de consolidar la versión final.
