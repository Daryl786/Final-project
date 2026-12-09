  ## Sesión 6 — Prueba 1
* **Fecha:** 09/12/2026 
* **Participantes:** Catherin Ohaco, Martin García, Romina Gilarde

• fallo técnico real: nodo que falló, el código 503, la causa (sobrecarga de Gemini), reintento, reejecución y el resultado.
• Incidencia: Error Python runner unavailable: Python 3 is missing from this system en el nodo Code, dado que la imagen base de n8n (n8nio/n8n:2.46.5) no incluye el ejecutable de Python 3 en modo interno.
• Solución: Se implementó la arquitectura de external task runners en el archivo compose.yaml:
    • En el servicio n8n, se configuraron las variables N8N_RUNNERS_ENABLED: "true", N8N_RUNNERS_MODE: external, N8N_RUNNERS_BROKER_LISTEN_ADDRESS: 0.0.0.0 y el token de autenticación N8N_RUNNERS_AUTH_TOKEN.
    • Se añadió el contenedor auxiliar n8n-runners (image: n8nio/runners:latest) conectado al broker (N8N_RUNNERS_TASK_BROKER_URI: http://n8n:5679/) con el mismo token de seguridad.

Permisos de importación de librerías estándar (n8n-task-runners.json)

• Incidencia: Bloqueo de seguridad en tiempo de ejecución (Import of standard library module 'json' is disallowed), ya que el entorno aislado (sandbox) de Python restringe por defecto los módulos nativos.
• Solución:
    • Se extrajo el archivo de configuración /etc/n8n-task-runners.json desde el contenedor n8n-runners.
    • En la sección "runner-type": "python" -> "env-overrides", se habilitó el permiso mediante "N8N_RUNNERS_STDLIB_ALLOW": "*".
    • Se montó el archivo modificado como volumen de solo lectura (./n8n-task-runners.json:/etc/n8n-task-runners.json:ro) en el servicio n8n-runners dentro de compose.yaml.

Limpieza y parseo de respuesta del modelo (Procesar JSON Python)

• Incidencia: Riesgo de fallo al deserializar la salida de Gemini cuando el modelo incluye delimitadores de bloque de código Markdown (json ... ).
• Solución: Se implementó un script en Python dentro del nodo Code que limpia espacios y etiquetas Markdown iniciales/finales antes de convertir el texto a estructura de datos con json.loads() y devolver el objeto limpio al webhook.
Estructuración de la respuesta en formato correo electrónico (Message a model)

• Objetivo / Incidencia: La respuesta inicial del modelo carecía de un formato de comunicación formal listo para enviar al usuario final, o requería estandarizar el tono institucional de Centro Horizonte.
• Solución: Se ajustaron las instrucciones del Prompt en el nodo de Gemini (Message a model) para que la respuesta generada adopte la estructura de un correo electrónico formal, incluyendo:
    • Saludo inicial cordial dirigido al consultante.
    • Cuerpo del mensaje claro, empático y fundamentado exclusivamente en la base de conocimiento extraída ({{ $json.data }}).
    • Cierre institucional y firma correspondiente a la organización, manteniendo siempre la salida encapsulada dentro de la estructura JSON esperada por el flujo.
