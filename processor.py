import json
import sys
import urllib.request
import urllib.error
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path

TAMANO_LOTE = 5
MAX_HILOS = 3

def cargar_configuracion(config_path: Path) -> dict:
    if not config_path.exists():
        print(f"[ERROR] No se encontró el archivo de configuración: {config_path}")
        sys.exit(1)
    try:
        return json.loads(config_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as e:
        print(f"[ERROR] El archivo {config_path} tiene un formato JSON inválido: {e}")
        sys.exit(1)

def cargar_estado(estado_path: Path) -> dict:
    if not estado_path.exists():
        return {}
    try:
        contenido = estado_path.read_text(encoding="utf-8").strip()
        if not contenido:
            return {}
        data = json.loads(contenido)
        if not isinstance(data, dict):
            raise ValueError("La raíz del archivo de estado debe ser un objeto JSON.")
        return data
    except Exception as e:
        print(f"[ERROR CRÍTICO] El archivo de estado '{estado_path}' está corrupto: {e}")
        print("Proceso detenido para evitar pérdida o sobrescritura de datos.")
        sys.exit(1)

def guardar_estado(estado_path: Path, estado: dict) -> None:
    estado_path.parent.mkdir(parents=True, exist_ok=True)
    estado_path.write_text(
        json.dumps(estado, indent=2, ensure_ascii=False),
        encoding="utf-8"
    )

def enviar_lote_n8n(webhook_url: str, sublote: list[dict], timeout: int = 90) -> tuple[list[dict], dict | None, str | None]:
    payload = {"consultas": sublote}
    datos = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        webhook_url,
        data=datos,
        headers={"Content-Type": "application/json"},
        method="POST"
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            cuerpo = resp.read().decode("utf-8")
            return sublote, json.loads(cuerpo), None
    except Exception as e:
        return sublote, None, f"Error al comunicarse con n8n: {e}"

def crear_registro_error(consulta_id: str, motivo: str) -> dict:
    return {
        "id": consulta_id,
        "category": "error",
        "status": "error",
        "answer": "",
        "reason": motivo,
        "sources": [],
        "updated_at": datetime.now(timezone.utc).isoformat()
    }

def validar_respuesta_item(consulta_id: str, res: dict | None) -> dict:
    if not isinstance(res, dict):
        return crear_registro_error(
            consulta_id,
            "n8n no devolvió un objeto válido para este ID en la lista de resultados."
        )

    if "error" in res and "status" not in res:
        return crear_registro_error(
            consulta_id,
            f"Error reportado por n8n: {res.get('error')} - {res.get('detalle', '')}"
        )

    campos_obligatorios = {"id", "category", "status", "answer", "reason", "sources"}
    faltantes = campos_obligatorios - set(res.keys())
    if faltantes:
        return crear_registro_error(
            consulta_id,
            f"Faltan campos obligatorios en la respuesta: {', '.join(sorted(faltantes))}"
        )

    if res.get("id") != consulta_id:
        return crear_registro_error(
            consulta_id,
            f"ID inconsistente: se esperaba '{consulta_id}' y se recibió '{res.get('id')}'."
        )

    status = res.get("status")
    category = res.get("category")
    answer = res.get("answer")
    reason = res.get("reason")
    sources = res.get("sources")

    if not isinstance(category, str) or not category.strip():
        return crear_registro_error(consulta_id, "El campo 'category' debe ser un texto no vacío.")

    if not isinstance(sources, list) or not all(isinstance(s, str) for s in sources):
        return crear_registro_error(consulta_id, "El campo 'sources' debe ser una lista de textos.")

    if status == "resolved":
        if not isinstance(answer, str) or not answer.strip():
            return crear_registro_error(
                consulta_id,
                "Inconsistencia: estado 'resolved' requiere un 'answer' (mail) no vacío."
            )
        if reason is not None:
            return crear_registro_error(
                consulta_id,
                "Inconsistencia: estado 'resolved' requiere que 'reason' sea null."
            )
        res["answer"] = " ".join(answer.split())

    elif status == "needs_review":
        if not isinstance(reason, str) or not reason.strip():
            return crear_registro_error(
                consulta_id,
                "Inconsistencia: estado 'needs_review' requiere un 'reason' explicativo."
            )
        if answer is None:
            res["answer"] = ""
        elif not isinstance(answer, str):
            return crear_registro_error(
                consulta_id,
                "Inconsistencia: 'answer' debe ser texto o cadena vacía."
            )

    else:
        return crear_registro_error(
            consulta_id,
            f"Valor de 'status' no permitido: '{status}'."
        )

    res["updated_at"] = datetime.now(timezone.utc).isoformat()
    return res
def imprimir_resumen(resueltas: int, revision: int, errores: int, omitidas: int, detalle_errores: list[str]) -> None:
    print("\n--- Resumen de ejecución ---")
    print(f"Resueltas (resolved)      : {resueltas}")
    print(f"A revisión (needs_review) : {revision}")
    print(f"Con error (error)         : {errores}")
    print(f"Omitidas (ya finalizadas) : {omitidas}")

    if detalle_errores:
        print("\n--- Detalle de errores ---")
        for err in detalle_errores:
            print(err)

def main() -> int:
    base_dir = Path(".").resolve()
    config = cargar_configuracion(base_dir / "config.json")

    inbox_dir = base_dir / config.get("inbox_dir", "inbox")
    estado_path = base_dir / config.get("state_file", "estado.json")
    webhook_url = config.get("webhook_url", "")
    timeout = int(config.get("timeout", 90))

    if not webhook_url:
        print("[ERROR] 'webhook_url' no está configurado en config.json.")
        return 1

    if not inbox_dir.exists():
        print(f"[AVISO] La carpeta '{inbox_dir}' no existe. Creándola...")
        inbox_dir.mkdir(parents=True, exist_ok=True)

    estado = cargar_estado(estado_path)
    archivos_txt = sorted(inbox_dir.glob("*.txt"))

    if not archivos_txt:
        print("No se encontraron archivos .txt en la carpeta inbox.")
        return 0

    consultas_pendientes = []
    omitidas = 0
    errores_locales = 0
    detalle_errores = []

    for archivo in archivos_txt:
        consulta_id = archivo.stem
        registro_previo = estado.get(consulta_id, {})
        estado_previo = registro_previo.get("status")

        if estado_previo in ("resolved", "needs_review"):
            print(f"[OMITIDO] '{consulta_id}' ya finalizó con estado '{estado_previo}'.")
            omitidas += 1
            continue

        try:
            pregunta = archivo.read_text(encoding="utf-8").strip()
        except Exception as e:
            motivo = f"No se pudo leer el archivo: {e}"
            estado[consulta_id] = crear_registro_error(consulta_id, motivo)
            detalle_errores.append(f"[ERROR] '{consulta_id}': {motivo}")
            errores_locales += 1
            continue

        if not pregunta:
            motivo = "El archivo de consulta está vacío."
            estado[consulta_id] = crear_registro_error(consulta_id, motivo)
            detalle_errores.append(f"[ERROR] '{consulta_id}': {motivo}")
            errores_locales += 1
            continue

        consultas_pendientes.append({
            "id": consulta_id,
            "question": pregunta
        })

    if not consultas_pendientes:
        guardar_estado(estado_path, estado)
        imprimir_resumen(0, 0, errores_locales, omitidas, detalle_errores)
        return 0

    sublotes = [
        consultas_pendientes[i:i + TAMANO_LOTE]
        for i in range(0, len(consultas_pendientes), TAMANO_LOTE)
    ]

    print(f"\nEnviando {len(consultas_pendientes)} consultas en {len(sublotes)} sub-lotes paralelos a n8n...")

    conteo = {"resolved": 0, "needs_review": 0, "error": 0}

    with ThreadPoolExecutor(max_workers=MAX_HILOS) as executor:
        futuros = [
            executor.submit(enviar_lote_n8n, webhook_url, sublote, timeout)
            for sublote in sublotes
        ]

        for futuro in as_completed(futuros):
            sublote, respuesta_n8n, error_red = futuro.result()

            if error_red:
                for item in sublote:
                    cid = item["id"]
                    estado[cid] = crear_registro_error(cid, error_red)
                    detalle_errores.append(f"[ERROR] '{cid}': {error_red}")
                    conteo["error"] += 1
                continue

            resultados = respuesta_n8n.get("resultados") if isinstance(respuesta_n8n, dict) else None

            if not isinstance(resultados, list):
                msg = "Respuesta de n8n inválida: se esperaba un objeto con la lista 'resultados'."
                for item in sublote:
                    cid = item["id"]
                    estado[cid] = crear_registro_error(cid, msg)
                    detalle_errores.append(f"[ERROR] '{cid}': {msg}")
                    conteo["error"] += 1
                continue

            mapa_resultados = {
                r.get("id"): r for r in resultados if isinstance(r, dict) and "id" in r
            }

            for item in sublote:
                cid = item["id"]
                validado = validar_respuesta_item(cid, mapa_resultados.get(cid))
                estado[cid] = validado
                st = validado["status"]
                conteo[st] += 1

                if st == "resolved":
                    print(f"[OK] '{cid}' -> resolved (categoría: {validado['category']}).")
                elif st == "needs_review":
                    print(f"[REVISIÓN] '{cid}' -> needs_review ({validado['reason']}).")
                else:
                    detalle_errores.append(f"[ERROR] '{cid}': {validado['reason']}")

    guardar_estado(estado_path, estado)
    imprimir_resumen(
        conteo["resolved"],
        conteo["needs_review"],
        errores_locales + conteo["error"],
        omitidas,
        detalle_errores
    )
    return 0

sys.exit(main())

