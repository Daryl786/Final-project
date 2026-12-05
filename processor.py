import argparse
import json
import logging
import os
import sys
from pathlib import Path
from http_client import WebhookError, call_n8n

# Rutas ancladas a la ubicación real de processor.py para que funcione en cualquier PC
BASE_DIR = Path(__file__).resolve().parent
CONFIG_PATH = BASE_DIR / "config.json"
EXAMPLE_CONFIG_PATH = BASE_DIR / "config.example.json"
LOG_PATH = BASE_DIR / "logs" / "processor.log"

VALID_CATEGORIES = {
    "institucion",
    "cursos",
    "inscripciones",
    "horarios",
    "calendario",
    "certificaciones",
    "fuera_de_alcance",
}

VALID_RESPONSE_STATUSES = {"resolved", "needs_review"}

VALID_SOURCES = {
    "institucion",
    "cursos",
    "inscripciones",
    "calendario",
    "certificaciones",
}


def setup_logging() -> logging.Logger:
    """Configura salida simultánea en consola y en logs/processor.log con fecha y hora."""
    LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
    logger = logging.getLogger("processor")
    logger.setLevel(logging.INFO)
    logger.handlers.clear()

    formatter = logging.Formatter(
        "%(asctime)s | %(levelname)s | %(message)s", datefmt="%Y-%m-%d %H:%M:%S"
    )

    file_handler = logging.FileHandler(LOG_PATH, encoding="utf-8")
    file_handler.setFormatter(formatter)

    console_handler = logging.StreamHandler(sys.stdout)
    console_handler.setFormatter(logging.Formatter("%(message)s"))

    logger.addHandler(file_handler)
    logger.addHandler(console_handler)
    return logger


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Procesador de consultas académicas con n8n."
    )
    parser.add_argument(
        "--inbox",
        type=str,
        help="Sobrescribe la carpeta inbox definida en config.json (ej. --inbox casos_propios)",
    )
    parser.add_argument(
        "--retry-all",
        action="store_true",
        help="Reprocesa todas las consultas incluso si ya tienen estado resolved o needs_review",
    )
    return parser.parse_args()


def resolve_project_path(raw_path: str) -> Path:
    """Convierte rutas relativas en absolutas respecto a la carpeta del proyecto."""
    p = Path(raw_path)
    return p if p.is_absolute() else (BASE_DIR / p).resolve()


def load_config(logger: logging.Logger) -> dict:
    """Lee config.json; si no existe, usa config.example.json como respaldo portable."""
    target_path = CONFIG_PATH if CONFIG_PATH.exists() else EXAMPLE_CONFIG_PATH

    if not target_path.exists():
        logger.error("No se encontró ni 'config.json' ni 'config.example.json'.")
        sys.exit(1)

    try:
        with open(target_path, "r", encoding="utf-8") as f:
            config = json.load(f)
    except json.JSONDecodeError as e:
        logger.error(f"'{target_path.name}' no es un JSON válido: {e}")
        sys.exit(1)

    if not config.get("webhook_url"):
        logger.error(f"Falta 'webhook_url' en '{target_path.name}'.")
        sys.exit(1)

    return config


def load_state(state_path: Path, logger: logging.Logger) -> dict:
    """Carga el historial previo. Si está corrupto, informa y detiene sin sobrescribir."""
    if not state_path.exists():
        return {}

    try:
        with open(state_path, "r", encoding="utf-8") as f:
            data = json.load(f)
        if not isinstance(data, dict):
            raise ValueError("La raíz del archivo de estado debe ser un objeto JSON.")
        return data
    except (json.JSONDecodeError, ValueError, OSError) as e:
        logger.error(f"[CRÍTICO] El archivo de estado '{state_path}' está corrupto: {e}")
        logger.error("Se preserva el archivo original sin sobrescribirlo.")
        sys.exit(1)


def save_state(state_path: Path, state: dict) -> None:
    """Crea directorios faltantes y guarda el estado de forma atómica (.tmp + replace)."""
    state_path.parent.mkdir(parents=True, exist_ok=True)
    temp_path = state_path.with_suffix(state_path.suffix + ".tmp")
    with open(temp_path, "w", encoding="utf-8") as f:
        json.dump(state, f, indent=2, ensure_ascii=False)
    os.replace(temp_path, state_path)


def make_error_entry(query_id: str, reason: str) -> dict:
    """Construye un registro de error técnico generado localmente por Python."""
    return {
        "id": query_id,
        "category": None,
        "status": "error",
        "answer": None,
        "reason": reason,
        "sources": [],
    }


def validate_response(response: dict, expected_id: str) -> tuple[bool, str]:
    """Valida las 6 propiedades y la coherencia lógica exigidas por especificacion_tecnica.md."""
    if not isinstance(response, dict):
        return False, "La respuesta no es un objeto JSON."

    required_keys = {"id", "category", "status", "answer", "reason", "sources"}
    if set(response.keys()) != required_keys:
        missing = required_keys - set(response.keys())
        extra = set(response.keys()) - required_keys
        return (
            False,
            f"Propiedades incorrectas (faltan: {missing or 'ninguna'}, sobran: {extra or 'ninguna'}).",
        )

    if response["id"] != expected_id:
        return False, f"ID recibido '{response['id']}' no coincide con '{expected_id}'."

    category = response["category"]
    if not isinstance(category, str) or category not in VALID_CATEGORIES:
        return False, f"Categoría inválida: '{category}'."

    status = response["status"]
    if not isinstance(status, str) or status not in VALID_RESPONSE_STATUSES:
        return False, f"Estado inválido devuelto por n8n: '{status}'."

    answer = response["answer"]
    reason = response["reason"]
    sources = response["sources"]

    if not isinstance(sources, list) or not all(isinstance(s, str) for s in sources):
        return False, "El campo 'sources' debe ser una lista de cadenas de texto."
    if len(sources) != len(set(sources)):
        return False, "El campo 'sources' contiene elementos duplicados."
    invalid_sources = [s for s in sources if s not in VALID_SOURCES]
    if invalid_sources:
        return False, f"Fuentes no permitidas en 'sources': {invalid_sources}."

    if status == "resolved":
        if not isinstance(answer, str) or not answer.strip():
            return False, "Status 'resolved' requiere 'answer' como texto no vacío."
        if reason is not None:
            return False, "Status 'resolved' requiere que 'reason' sea null."
        if len(sources) == 0:
            return False, "Status 'resolved' requiere al menos una fuente en 'sources'."

    elif status == "needs_review":
        if answer is not None:
            return False, "Status 'needs_review' requiere que 'answer' sea null."
        if not isinstance(reason, str) or not reason.strip():
            return False, "Status 'needs_review' requiere una explicación no vacía en 'reason'."

    return True, ""


def main() -> None:
    args = parse_args()
    logger = setup_logging()

    # 1. Leer configuración
    config = load_config(logger)
    webhook_url = config["webhook_url"]
    raw_inbox = args.inbox if args.inbox else config.get("inbox_dir", "inbox")
    inbox_dir = resolve_project_path(raw_inbox)
    state_path = resolve_project_path(config.get("state_file", "data/state.json"))
    timeout = config.get("timeout", 90)

    # 2. Cargar estados previos primero (fail-fast si el JSON está corrupto)
    state = load_state(state_path, logger)

    # 3. Revisar carpeta inbox
    if not inbox_dir.exists() or not inbox_dir.is_dir():
        logger.info(f"[INFO] La carpeta '{inbox_dir}' no existe. Finalizando sin solicitudes.")
        return

    txt_files = sorted(inbox_dir.glob("*.txt"))
    if not txt_files:
        logger.info("[INFO] Inbox vacío. No hay consultas para procesar.")
        return

    stats = {"resolved": 0, "needs_review": 0, "error": 0, "skipped": 0}

    # 4. Filtrar por estado antes de leer archivos del disco
    for file_path in txt_files:
        query_id = file_path.stem

        current = state.get(query_id)
        if (
            not args.retry_all
            and isinstance(current, dict)
            and current.get("status") in VALID_RESPONSE_STATUSES
        ):
            logger.info(
                f"[OMITIDO] '{query_id}' ya finalizó con estado '{current['status']}'."
            )
            stats["skipped"] += 1
            continue

        # 5. Leer y verificar contenido del archivo (incluyendo errores de codificación)
        try:
            question = file_path.read_text(encoding="utf-8").strip()
        except UnicodeDecodeError:
            logger.error(f"[ERROR] '{file_path.name}' no está codificado en UTF-8 válido.")
            state[query_id] = make_error_entry(
                query_id, "El archivo no está codificado en UTF-8 válido."
            )
            save_state(state_path, state)
            stats["error"] += 1
            continue
        except OSError as e:
            logger.error(f"[ERROR] No se pudo leer '{file_path.name}': {e}")
            state[query_id] = make_error_entry(query_id, f"Error de lectura de archivo: {e}")
            save_state(state_path, state)
            stats["error"] += 1
            continue

        if not question:
            logger.error(
                f"[ERROR] '{query_id}' está vacío. Registrando error sin enviar a n8n."
            )
            state[query_id] = make_error_entry(query_id, "El archivo de consulta está vacío.")
            save_state(state_path, state)
            stats["error"] += 1
            continue

        # 6. Enviar consulta a n8n
        logger.info(f"[ENVIANDO] '{query_id}'...")
        payload = {"id": query_id, "question": question}

        try:
            response = call_n8n(webhook_url, payload, timeout=timeout)
        except WebhookError as e:
            logger.error(f"[ERROR] Fallo técnico en '{query_id}': {e}")
            state[query_id] = make_error_entry(query_id, str(e))
            save_state(state_path, state)
            stats["error"] += 1
            continue
        except Exception as e:
            logger.error(f"[ERROR] Error inesperado en '{query_id}': {e}")
            state[query_id] = make_error_entry(
                query_id, f"Error inesperado de red/cliente: {e}"
            )
            save_state(state_path, state)
            stats["error"] += 1
            continue

        # 7. Validar contrato y persistir inmediatamente
        is_valid, err_msg = validate_response(response, query_id)
        if not is_valid:
            logger.error(f"[ERROR] Respuesta inválida en '{query_id}': {err_msg}")
            state[query_id] = make_error_entry(
                query_id, f"Contrato JSON inválido: {err_msg}"
            )
            stats["error"] += 1
        else:
            status = response["status"]
            logger.info(
                f"[OK] '{query_id}' -> status: '{status}', category: '{response['category']}'."
            )
            state[query_id] = response
            stats[status] += 1

        save_state(state_path, state)

    # 8. Resumen final de ejecución
    logger.info("\n--- Resumen de ejecución ---")
    logger.info(f"Resueltas (resolved)      : {stats['resolved']}")
    logger.info(f"A revisión (needs_review) : {stats['needs_review']}")
    logger.info(f"Con error (error)         : {stats['error']}")
    logger.info(f"Omitidas (ya finalizadas) : {stats['skipped']}")


if __name__ == "__main__":
    main()
