# Sistema inteligente de gestión de consultas — Centro Horizonte

Prototipo que lee consultas de archivos de texto, las envía a un workflow de **n8n** que usa **Gemini** y la documentación institucional, y guarda los resultados en un archivo JSON. Cada consulta termina como **respondida con fuentes** (`resolved`) o **derivada a revisión humana** (`needs_review`). Los fallos técnicos se registran como `error` y se pueden reintentar.

Todos los datos son sintéticos (el Centro Horizonte es una institución ficticia).

## Equipo

> Completar con los nombres reales.

- Catherine Ohaco
- Romina Gilarde
- Martin Garcia

## Cómo funciona

```text
inbox/consulta_XXX.txt
        │
        ▼
[Python: processor.py]  lee el archivo, usa el nombre sin extensión como id,
                        omite las consultas ya finalizadas
        │  POST {"id": "...", "question": "..."}
        ▼
[n8n: Webhook] → lee knowledge/knowledge_base.md → extrae el texto
        │
        ▼
[Gemini] recibe la política, la documentación completa y la pregunta
        │  devuelve un JSON con el contrato
        ▼
[n8n: Code + Respond to Webhook] convierte el texto en objeto y lo devuelve
        │
        ▼
[Python] valida el contrato y guarda el resultado en data/state.json
```

### Responsabilidades

| Componente | Hace | No hace |
|---|---|---|
| **Python** | Leer la configuración y las consultas; no enviar las vacías; llamar a n8n; validar el contrato JSON; guardar el estado; registrar errores | Decidir si una respuesta es correcta en contenido |
| **n8n** | Recibir la consulta; leer la documentación; armar el prompt; llamar a Gemini; devolver el JSON | Guardar estado entre ejecuciones |
| **Gemini** | Clasificar el tema; decidir `resolved` o `needs_review`; redactar la respuesta usando solo la documentación | Inventar datos que no están en la documentación |

### Estados

| Estado | Quién lo decide | Qué significa | ¿Se reenvía en la próxima ejecución? |
|---|---|---|---|
| `resolved` | Gemini | Todas las partes se respondieron con información explícita de la documentación | No |
| `needs_review` | Gemini | Falta información, es ambigua, está fuera de alcance o requiere a una persona | No |
| `error` | Python | Fallo técnico (conexión, respuesta inválida, consulta vacía) | Sí, un intento por ejecución |

### Contrato de la respuesta

n8n devuelve un objeto con estos seis campos (detalle en [`especificacion_tecnica.md`](especificacion_tecnica.md)):

| Campo | Requisito |
|---|---|
| `id` | Cadena idéntica al identificador recibido |
| `category` | `institucion`, `cursos`, `inscripciones`, `horarios`, `calendario`, `certificaciones` o `fuera_de_alcance` |
| `status` | `resolved` o `needs_review` |
| `answer` | Texto no vacío si es `resolved`; `null` si es `needs_review` |
| `reason` | `null` si es `resolved`; explicación no vacía si es `needs_review` |
| `sources` | Lista sin duplicados con secciones usadas: `institucion`, `cursos`, `inscripciones`, `calendario`, `certificaciones` |

## Requisitos

- Docker con Compose v2 o posterior.
- Python 3.11 o posterior (probado con Python 3.15 en Windows).
- Conexión a Internet.
- Una clave gratuita de Gemini API ([Google AI Studio](https://aistudio.google.com/apikey)).
- Modelo previsto: `gemini-3.5-flash-lite`.

No se necesita instalar ninguna biblioteca de Python: se usa solo la biblioteca estándar.

## Configuración (desde una copia limpia)

Los comandos son para PowerShell en Windows. En Linux, macOS o WSL se usan los mismos, cambiando `copy` por `cp` y `\` por `/` en las rutas.

### 1. Iniciar n8n

En la carpeta que contiene `compose.yaml`:

```powershell
docker compose up -d --wait
docker compose ps
```

Si el puerto 5678 está ocupado, ver la [guía de inicio](guia_de_inicio.md).

### 2. Crear la cuenta local de n8n

Abrir <http://localhost:5678> (la dirección debe decir `localhost`, no `n8n.cloud`) y crear la cuenta local.

### 3. Crear la credencial de Gemini

En n8n, crear una credencial de **Google Gemini (PaLM) API** con la clave propia. La clave no se guarda en este repositorio.

### 4. Importar y publicar el workflow

1. En n8n, menú de workflows → **Import from file** → elegir `workflow.json`.
2. Abrir el nodo **Message a model** y seleccionar la credencial de Gemini creada en el paso anterior.
3. Verificar que el modelo sea `gemini-3.5-flash-lite`.
4. Hacer clic en **Publish**.

La URL de producción del Webhook debe ser `http://localhost:5678/webhook/consultas`.

### 5. Verificar la documentación dentro del contenedor

```powershell
docker compose exec n8n ls -l /files/knowledge/knowledge_base.md
```

### 6. Crear la configuración del procesador

```powershell
copy config.example.json config.json
```

Contenido de `config.example.json`:

```json
{
  "webhook_url": "http://127.0.0.1:5678/webhook/consultas",
  "inbox_dir": "inbox",
  "state_file": "data/state.json"
}
```

`config.json` y `data/state.json` son locales y no se suben al repositorio.

## Ejecución

Siempre desde la carpeta del proyecto (las rutas de la configuración son relativas):

```powershell
python processor.py
```

El programa:

1. Lee la configuración y los archivos `.txt` de `inbox/` (el nombre sin extensión es el identificador).
2. Carga `data/state.json` si existe; si no, empieza con un diccionario vacío.
3. Omite las consultas `resolved` y `needs_review`.
4. Envía el resto a n8n, valida cada respuesta y guarda el resultado.
5. Muestra un resumen de la ejecución.

Casos contemplados:

| Situación | Comportamiento |
|---|---|
| Inbox vacío | Termina sin enviar solicitudes |
| Consulta vacía | Registra `error` sin enviarla a n8n |
| Fallo de conexión o respuesta inválida | Registra `error` con el motivo y conserva los resultados anteriores |
| Archivo de estado corrupto | Informa el problema y no lo sobrescribe |

Para procesar una consulta nueva, agregar un archivo con un identificador nuevo (por ejemplo `inbox/consulta_013.txt`). No se debe cambiar el contenido de una consulta ya finalizada manteniendo su identificador.

## Reproducir las pruebas

Los resultados, con el esperado de cada caso definido antes de ejecutar, están en [`docs/pruebas.md`](docs/pruebas.md). Para repetirlas:

> Las pruebas que alteran archivos de estado se hacen sobre una copia.

| Prueba | Cómo repetirla |
|---|---|
| Doce consultas públicas | Borrar o mover `data/state.json` y ejecutar `python processor.py` |
| Persistencia | Ejecutar `python processor.py` dos veces seguidas: la segunda debe omitir las consultas finalizadas |
| Reintento de errores | Detener n8n (`docker compose stop`), ejecutar el procesador (quedan en `error`), iniciar n8n (`docker compose up -d --wait`) y ejecutar de nuevo |
| Consulta vacía | Crear `inbox/consulta_vacia.txt` sin texto o solo con espacios y ejecutar |
| Estado corrupto | Con el estado copiado en otra ruta, dañar el JSON a mano, apuntar `state_file` a esa copia y ejecutar |
| Respuesta que incumple el contrato | [Completar: cómo la simularon] |
| Consultas propias | Agregar archivos `.txt` nuevos a `inbox/` |

[Completar: comandos o pasos exactos que usó el equipo para las pruebas de contrato y de modificación del workflow.]

## Limitaciones conocidas

> Actualizar con los resultados finales de `docs/pruebas.md`.

- **El contenido de Gemini no es determinista.** Una misma consulta puede dar resultados distintos entre ejecuciones. Python valida el formato del contrato, pero no comprueba que la respuesta esté realmente respaldada por la documentación: eso se revisó manualmente en las pruebas.
- **Fallos intermitentes de formato.** En la primera ejecución, dos consultas devolvieron HTTP 500 porque el nodo Code de n8n no pudo convertir en JSON el texto de Gemini. Al reintentar funcionaron. [Actualizar con la causa si se confirma.]
- **Derivaciones incorrectas en la línea base.** Las consultas `consulta_009` y `consulta_011` (cursos presenciales en enero de 2027) se resolvieron cuando según la política debían derivarse. [Actualizar con el resultado de la modificación.]
- **Python en n8n no está disponible.** La imagen de n8n del starter no incluye Python 3, por eso el nodo Code usa JavaScript.
- **Cuotas de la capa gratuita de Gemini.** Muchas consultas seguidas pueden agotar el límite.
- **Disponibilidad del modelo.** Si `gemini-3.5-flash-lite` no está disponible en otra cuenta, consultar al mentor antes de sustituirlo.
- **Un solo documento de conocimiento**, enviado completo en cada solicitud. No hay búsqueda por similitud (RAG).
- **No hay vigilancia continua** de la carpeta: el procesamiento se hace al ejecutar el programa.
- **Datos sintéticos únicamente.** Con datos reales aparecerían riesgos de privacidad que este prototipo no cubre (ver la sección "Uso responsable de IA" en `docs/diseno.md`).

## Estructura del repositorio

| Archivo o carpeta | Función |
|---|---|
| `processor.py` | Programa principal |
| `http_client.py` | Función `call_n8n` para el transporte HTTP (proporcionada) |
| `compose.yaml` | Instancia local de n8n con versión fijada |
| `config.example.json` | Configuración de ejemplo, sin secretos |
| `workflow.json` | Workflow de n8n exportado, con el prompt |
| `knowledge/knowledge_base.md` | Documentación sintética del Centro Horizonte |
| `inbox/consulta_*.txt` | Consultas de entrada |
| `data/` | Archivos de ejecución locales (estado) |
| `docs/` | Diseño, bitácora y pruebas |
| `presentacion/` | Presentación y guía de la demostración |

## Documentación

- [Diseño de la solución](docs/diseno.md)
- [Bitácora del equipo](docs/bitacora.md)
- [Registro de pruebas](docs/pruebas.md)
- [Presentación y demostración](presentacion/README.md)
- [Especificación técnica](especificacion_tecnica.md)
- [Guía de inicio](guia_de_inicio.md)
- [Criterios de evaluación](criterios_evaluacion.md)
