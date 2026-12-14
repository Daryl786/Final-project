EVIDENCIAS DE TERMINAL 

=== Primera ejecucion de las 12 consultas (linea base, 4/12/2026) ===
PS C:\Users\Marti\OneDrive\Desktop\utec_integrador_starter> python processor.py
[ENVIANDO] 'consulta_001'...
[OK] 'consulta_001' -> status: 'resolved', category: 'cursos'.
[ENVIANDO] 'consulta_002'...
[OK] 'consulta_002' -> status: 'resolved', category: 'horarios'.
[ENVIANDO] 'consulta_003'...
[OK] 'consulta_003' -> status: 'resolved', category: 'inscripciones'.
[ENVIANDO] 'consulta_004'...
[OK] 'consulta_004' -> status: 'resolved', category: 'cursos'.
[ENVIANDO] 'consulta_005'...
[ERROR] Fallo técnico en 'consulta_005': El Webhook devolvió HTTP 500
[ENVIANDO] 'consulta_006'...
[OK] 'consulta_006' -> status: 'resolved', category: 'institucion'.
[ENVIANDO] 'consulta_007'...
[OK] 'consulta_007' -> status: 'resolved', category: 'cursos'.
[ENVIANDO] 'consulta_008'...
[OK] 'consulta_008' -> status: 'resolved', category: 'cursos'.
[ENVIANDO] 'consulta_009'...
[OK] 'consulta_009' -> status: 'resolved', category: 'inscripciones'.
[ENVIANDO] 'consulta_010'...
[ERROR] Fallo técnico en 'consulta_010': El Webhook devolvió HTTP 500
[ENVIANDO] 'consulta_011'...
[OK] 'consulta_011' -> status: 'resolved', category: 'calendario'.
[ENVIANDO] 'consulta_012'...
[OK] 'consulta_012' -> status: 'needs_review', category: 'cursos'.

--- Resumen de ejecución ---
Resueltas (resolved)      : 9
A revisión (needs_review) : 1
Con error (error)         : 2
Omitidas (ya finalizadas) : 0


=== Segunda ejecucion, mismo inbox (persistencia y reintento de errores) ===
PS C:\Users\Marti\OneDrive\Desktop\utec_integrador_starter> python processor.py
[OMITIDO] 'consulta_001' ya finalizó con estado 'resolved'.
[OMITIDO] 'consulta_002' ya finalizó con estado 'resolved'.
[OMITIDO] 'consulta_003' ya finalizó con estado 'resolved'.
[OMITIDO] 'consulta_004' ya finalizó con estado 'resolved'.
[ENVIANDO] 'consulta_005'...
[OK] 'consulta_005' -> status: 'resolved', category: 'certificaciones'.
[OMITIDO] 'consulta_006' ya finalizó con estado 'resolved'.
[OMITIDO] 'consulta_007' ya finalizó con estado 'resolved'.
[OMITIDO] 'consulta_008' ya finalizó con estado 'resolved'.
[OMITIDO] 'consulta_009' ya finalizó con estado 'resolved'.
[ENVIANDO] 'consulta_010'...
[OK] 'consulta_010' -> status: 'needs_review', category: 'inscripciones'.
[OMITIDO] 'consulta_011' ya finalizó con estado 'resolved'.
[OMITIDO] 'consulta_012' ya finalizó con estado 'needs_review'.

--- Resumen de ejecución ---
Resueltas (resolved)      : 1
A revisión (needs_review) : 1
Con error (error)         : 0
Omitidas (ya finalizadas) : 10


=== Prueba manual del webhook sin nodo Respond to Webhook (error esperado) ===
urllib.error.HTTPError: HTTP Error 500: Internal Server Error


=== Mensajes de error del navegador y de n8n ===
{"code":404,"message":"The requested webhook \"http:/127.0.0.1:5678/healthz\" is not registered.","hint":"Click the 'Execute workflow' button on the canvas, then try again. (In test mode, the webhook only works for one call after you click this button)"}

{"code":404,"message":"This webhook is not registered for GET requests. Did you mean to make a POST request?"}

## Comparación de una mejora

- Cambio propuesto: Incorporación de la "Regla de Todo o Nada" en el prompt del nodo Message a model (Google Gemini models/gemini-3.5-flash-lite) en n8n, prohibiendo explícitamente responder de forma parcial (resolved) cuando una consulta mixta incluye preguntas sin respaldo en knowledge_base.md.
- Por qué se propuso: En la corrida inicial, ante consultas mixtas como consulta_009 (edad + cursos presenciales en enero 2027) y consulta_010 (inscripción + pago en cuotas), el modelo devolvía status: "resolved" respondiendo la parte conocida y aclarando en el cuerpo del correo que no había información publicada sobre el resto, en lugar de derivarlas a revisión humana (needs_review).
- Resultados antes / después (conjunto completo de 14 consultas en 3 sub-lotes):
  - Antes (sin regla explícita de Todo o Nada):
    - Resueltas (resolved): 13
    - A revisión (needs_review): 1 (consulta_012)
    - Con error (error): 0
    - Problema: consulta_009 y consulta_010 se marcaban como resolved con respuestas parciales.
  - Después (con regla de Todo o Nada en Message a model):
    - Resueltas (resolved): 11 (consulta_001 a 008, 011, 013, 014)
    - A revisión (needs_review): 3 (consulta_009, consulta_010, consulta_012)
    - Con error (error): 0
    - Mejora verificada: consulta_009 y consulta_010 pasaron correctamente a needs_review con motivo explícito en reason y answer: "".
- Regresiones y casos fallidos conservados:
  - No se introdujeron regresiones ni errores de formato JSON (error: 0).
  - En casos límite como consulta_011, 013 y 014, el modelo siguió resolviendo (resolved) al inferir la respuesta desde las políticas generales del documento (gratuidad y plazos cerrados), comportamiento que se mantiene documentado como margen interpretativo propio de un LLM.
