# Uso responsable de IA: documentación y descripción de los procesos

Retomen lo trabajado en el taller de IA Responsable para **analizar las decisiones, los datos y las limitaciones de su solución**.

El propósito es aplicar los principios de **equidad, justicia y transparencia** a aspectos concretos del proyecto, utilizando evidencias del desarrollo y de las pruebas.

## Aspectos para analizar

### Datos

- ¿Qué documentación y consultas utiliza el sistema?
- ¿Qué información falta o puede resultar ambigua?
- ¿Qué sesgos, vacíos o limitaciones podrían afectar las respuestas?
- ¿Cómo reconoce el sistema que no tiene información suficiente?

**En este proyecto, la documentación se utiliza como contexto para Gemini; no se está entrenando el modelo.**

### Herramientas y procesos

- ¿Qué tecnologías, modelo y fuentes utilizaron?
- ¿Qué decisiones relevantes tomaron durante el desarrollo y por qué?
- ¿Cómo verificaron las respuestas y el material generado con IA?
- ¿Qué evidencias permiten explicar los cambios realizados?

### Seguridad y privacidad

- ¿Qué información se envía a Gemini y qué información se guarda localmente?
- ¿Cómo protegen las claves y credenciales?
- ¿Cómo verifican que los archivos, las capturas y la entrega no expongan información sensible?
- ¿Qué riesgos adicionales aparecerían si el sistema utilizara datos reales?

### Funcionalidades y limitaciones

- ¿Está definido qué puede hacer el sistema y qué queda fuera de su alcance?
- ¿Cómo comunica que una consulta necesita revisión humana?
- ¿Qué ocurre ante consultas ambiguas, incompletas o escritas de formas diferentes?
- ¿Cómo comunicarían sus limitaciones a una persona que utilizara la herramienta?

## Análisis y propuestas de mejora

A partir de los aspectos anteriores:

- Identifiquen **riesgos o limitaciones concretos** de su solución.
- Expliquen sus posibles consecuencias y a quiénes podrían afectar.
- Fundamenten el análisis con **documentación, decisiones o resultados de pruebas**.
- Propongan medidas para reducir los riesgos.
- Distingan las **medidas implementadas** de las **mejoras pendientes**.

Las preguntas son orientadoras. Organicen el análisis alrededor de los aspectos relevantes para su sistema y eviten respuestas generales sin relación con el proyecto.

## Dónde documentarlo

Incluyan una sección **“Uso responsable de IA”** en `docs/diseno.md`.

Pueden referenciar resultados de `docs/pruebas.md` y decisiones registradas en `docs/bitacora.md`, sin duplicar su contenido.

## Criterios para revisar el análisis

| Criterio | Qué se espera |
|---|---|
| **Identificación de aspectos relevantes** | Reconocer datos, procesos, actores o riesgos relacionados con las características del sistema. |
| **Profundidad del análisis** | Explicar los problemas detectados y sus posibles consecuencias, más allá de describir la herramienta. |
| **Fundamentación** | Apoyar las conclusiones en pruebas, documentación técnica u otras fuentes pertinentes. |
| **Reflexión y propuestas de mejora** | Plantear medidas concretas para reducir riesgos o mejorar la solución. |