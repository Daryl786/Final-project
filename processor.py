import json
import sys
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
CONFIG_PATH = BASE_DIR / "config.json"
INBOX_DIR = BASE_DIR / "inbox"
ESTADO_PATH = BASE_DIR / "estado.json"

TAMANO_LOTE = 5
MAX_HILOS = 3

CATEGORIAS_VALIDAS = {
    "institucion",
    "cursos",
    "inscripciones",
    "horarios",
    "calendario",
    "certificaciones",
    "fuera_de_alcance",
}

FUENTES_VALIDAS = {
    "institucion",
    "cursos",
    "inscripciones",
    "calendario",
    "certificaciones",
}


def cargar_configuracion() -> dict:
    if not CONFIG_PATH.exists():
        print(f"[CRITICAL] No se encontró el archivo de configuración: {CONFIG_PATH}", file=sys.stderr)
        sys.exit(1)
    try:
        with CONFIG_PATH.open("r", encoding="utf-8") as f:
            config = json.load(f)
    except json.JSONDecodeError as exc:
        print(f"[CRITICAL] El archivo config.json tiene un formato JSON inválido: {exc}", file=sys.stderr)
        sys.exit(1)
    except Exception as exc:
        print(f"[CRITICAL] Error inesperado al leer config.json: {exc}", file=sys.stderr)
        sys.exit(1)

    if not isinstance(config, dict) or not config.get("webhook_url"):
        print("[CRITICAL] El archivo config.json debe definir una 'webhook_url' válida.", file=sys.stderr)
        sys.exit(1)

    return config


def cargar_estado() -> dict:
    if not ESTADO_PATH.exists():
        return {}
    try:
        with ESTADO_PATH.open("r", encoding="utf-8") as f:
            contenido = f.read().strip()
            if not contenido:
                return {}
            estado = json.loads(contenido)
    except json.JSONDecodeError as exc:
        print(f"[CRITICAL] El archivo de estado está corrupto ({ESTADO_PATH}): {exc}", file=sys.stderr)
        sys.exit(1)
    except Exception as exc:
        print(f"[CRITICAL] No se pudo leer el archivo de estado: {exc}", file=sys.stderr)
        sys.exit(1)

    if not isinstance(estado, dict):
        print("[CRITICAL] El archivo de estado debe contener un objeto JSON en la raíz.", file=sys.stderr)
        sys.exit(1)

    return estado


def guardar_estado(estado: dict) -> None:
    try:
        with ESTADO_PATH.open("w", encoding="utf-8") as f:
            json.dump(estado, f, ensure_ascii=False, indent=2)
    except Exception as exc:
        print(f"[ERROR] No se pudo guardar el archivo de estado ({ESTADO_PATH}): {exc}", file=sys.stderr)


def enviar_lote_n8n(webhook_url: str, sub_lote: list[dict], timeout: int = 90) -> tuple[bool, list | str]:
    payload = json.dumps({"consultas": sub_lote}).encode("utf-8")
    req = urllib.request.Request(
        webhook_url,
        data=payload,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as response:
            status_code = response.getcode()
            raw_body = response.read().decode("utf-8")
            if status_code < 200 or status_code >= 300:
                return False, f"El Webhook devolvió un código HTTP inesperado: {status_code}"
    except urllib.error.HTTPError as exc:
        detalle = exc.read().decode("utf-8", errors="replace")
        return False, f"El Webhook devolvió HTTP {exc.code}: {detalle[:250]}"
    except urllib.error.URLError as exc:
        return False, f"No se pudo conectar con n8n ({exc.reason})."
    except TimeoutError:
        return False, f"Tiempo de espera agotado ({timeout}s) esperando respuesta de n8n."
    except Exception as exc:
        return False, f"Error inesperado de red al llamar a n8n: {exc}"

    try:
        data = json.loads(raw_body)
    except json.JSONDecodeError as exc:
        return False, f"n8n devolvió una respuesta que no es JSON válido: {exc}"

    if not isinstance(data, dict) or "resultados" not in data or not isinstance(data["resultados"], list):
        return False, "La respuesta de n8n no contiene la lista 'resultados' esperada."

    return True, data["resultados"]


def crear_registro_error(consulta_id: str, mensaje_error: str) -> dict:
    return {
        "id": consulta_id,
        "category": "fuera_de_alcance",
        "status": "error",
        "answer": None,
        "reason": mensaje_error,
        "sources": [],
        "updated_at": datetime.now(timezone.utc).isoformat(),
    }


def validar_respuesta_item(consulta_id: str, res: dict | None) -> dict:
    if not isinstance(res, dict):
        return crear_registro_error(
            consulta_id,
            "n8n no devolvió un objeto válido para este ID en la lista de resultados.",
        )

    if "error" in res and "status" not in res:
        return crear_registro_error(
            consulta_id,
            f"Error reportado por n8n: {res.get('error')} - {res.get('detalle', '')}",
        )

    campos_obligatorios = {"id", "category", "status", "answer", "reason", "sources"}
    faltantes = campos_obligatorios - set(res.keys())
    if faltantes:
        return crear_registro_error(
            consulta_id,
            f"Faltan campos obligatorios en la respuesta: {', '.join(sorted(faltantes))}",
        )

    if res.get("id") != consulta_id:
        return crear_registro_error(
            consulta_id,
            f"ID inconsistente: se esperaba '{consulta_id}' y se recibió '{res.get('id')}'.",
        )

    status = res.get("status")
    category = res.get("category")
    answer = res.get("answer")
    reason = res.get("reason")
    sources = res.get("sources")

    if not isinstance(category, str) or category not in CATEGORIAS_VALIDAS:
        return crear_registro_error(
            consulta_id,
            f"Categoría no válida: '{category}'.",
        )

    if not isinstance(sources, list) or not all(isinstance(s, str) and s in FUENTES_VALIDAS for s in sources):
        return crear_registro_error(
            consulta_id,
            f"Fuentes inválidas en 'sources': {sources}",
        )
    res["sources"] = list(dict.fromkeys(sources))

    if status == "resolved":
        if not res["sources"]:
            return crear_registro_error(
                consulta_id,
                "Inconsistencia: estado 'resolved' requiere al menos una fuente en 'sources'.",
            )
        if not isinstance(answer, str) or not answer.strip():
            return crear_registro_error(
                consulta_id,
                "Inconsistencia: estado 'resolved' requiere un 'answer' no vacío.",
            )
        if reason is not None:
            return crear_registro_error(
                consulta_id,
                "Inconsistencia: estado 'resolved' requiere que 'reason' sea null.",
            )
        res["answer"] = " ".join(answer.split())

    elif status == "needs_review":
        if not isinstance(reason, str) or not reason.strip():
            return crear_registro_error(
                consulta_id,
                "Inconsistencia: estado 'needs_review' requiere un 'reason' explicativo.",
            )
        if answer not in (None, ""):
            return crear_registro_error(
                consulta_id,
                "Inconsistencia: estado 'needs_review' requiere que 'answer' sea null.",
            )
        res["answer"] = None

    else:
        return crear_registro_error(
            consulta_id,
            f"Valor de 'status' no permitido: '{status}'.",
        )

    res["updated_at"] = datetime.now(timezone.utc).isoformat()
    return res


def main() -> int:
    config = cargar_configuracion()
    webhook_url = config["webhook_url"]
    estado = cargar_estado()

    if not INBOX_DIR.exists() or not INBOX_DIR.is_dir():
        print(f"[CRITICAL] No se encontró la carpeta de entrada: {INBOX_DIR}", file=sys.stderr)
        return 1

    archivos = sorted(INBOX_DIR.glob("*.txt"))
    if not archivos:
        print(f"[INFO] No se encontraron archivos .txt en {INBOX_DIR}.")
        return 0

    contadores = {
        "resolved": 0,
        "needs_review": 0,
        "error": 0,
        "omitidas": 0,
    }

    pendientes = []

    for archivo in archivos:
        consulta_id = archivo.stem
        registro_previo = estado.get(consulta_id)

        if isinstance(registro_previo, dict) and registro_previo.get("status") in {"resolved", "needs_review"}:
            print(f"[OMITIDO] '{consulta_id}' ya finalizó con estado '{registro_previo.get('status')}'.")
            contadores["omitidas"] += 1
            continue

        try:
            with archivo.open("r", encoding="utf-8") as f:
                pregunta = f.read().strip()
        except Exception as exc:
            msg = f"No se pudo leer el archivo '{archivo.name}': {exc}"
            print(f"[ERROR] {msg}")
            estado[consulta_id] = crear_registro_error(consulta_id, msg)
            contadores["error"] += 1
            continue

        if not pregunta:
            msg = "El archivo está vacío."
            print(f"[ERROR] '{consulta_id}': {msg}")
            estado[consulta_id] = crear_registro_error(consulta_id, msg)
            contadores["error"] += 1
            continue

        pendientes.append({"id": consulta_id, "pregunta": pregunta})

    if pendientes:
        sub_lotes = [pendientes[i : i + TAMANO_LOTE] for i in range(0, len(pendientes), TAMANO_LOTE)]
        print(
            f"[INFO] Procesando {len(pendientes)} consulta(s) en {len(sub_lotes)} sub-lote(s) "
            f"(máximo {TAMANO_LOTE} por lote, hasta {MAX_HILOS} hilos en paralelo)..."
        )

        with ThreadPoolExecutor(max_workers=MAX_HILOS) as executor:
            futuros = {
                executor.submit(enviar_lote_n8n, webhook_url, sub_lote): sub_lote
                for sub_lote in sub_lotes
            }

            for futuro in as_completed(futuros):
                sub_lote = futuros[futuro]
                ids_sub_lote = [c["id"] for c in sub_lote]

                try:
                    exito, resultados = futuro.result()
                except Exception as exc:
                    exito = False
                    resultados = f"Excepción no controlada en hilo de ejecución: {exc}"

                if not exito:
                    print(f"[ERROR] Fallo en sub-lote {ids_sub_lote}: {resultados}")
                    for item in sub_lote:
                        cid = item["id"]
                        estado[cid] = crear_registro_error(cid, str(resultados))
                        contadores["error"] += 1
                    continue

                mapa_resultados = {r.get("id"): r for r in resultados if isinstance(r, dict)}

                for item in sub_lote:
                    cid = item["id"]
                    res_crudo = mapa_resultados.get(cid)
                    registro_validado = validar_respuesta_item(cid, res_crudo)
                    estado[cid] = registro_validado

                    st = registro_validado["status"]
                    contadores[st] += 1

                    if st == "error":
                        print(f"[ERROR] '{cid}': {registro_validado['reason']}")
                    else:
                        print(f"[OK] '{cid}' -> status: '{st}', category: '{registro_validado['category']}'.")

    guardar_estado(estado)

    print("\n--- Resumen de ejecución ---")
    print(f"Resueltas (resolved)      : {contadores['resolved']}")
    print(f"A revisión (needs_review) : {contadores['needs_review']}")
    print(f"Con error (error)         : {contadores['error']}")
    print(f"Omitidas (ya finalizadas) : {contadores['omitidas']}")

    return 0


if __name__ == "__main__":
    sys.exit(main())
