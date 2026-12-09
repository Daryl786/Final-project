import json
import sys
import urllib.request
import urllib.error
from datetime import datetime, timezone
from pathlib import Path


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


def enviar_lote_n8n(webhook_url: str, payload: dict, timeout: int = 90) -> dict:
    datos = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        webhook_url,
        data=datos,
        headers={"Content-Type": "application/json"},
        method="POST"
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        cuerpo = resp.read().decode("utf-8")
        return json.loads(cuerpo)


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


def main():
    base_dir = Path(__file__).resolve().parent
    config = cargar_configuracion(base_dir / "config.json")

    inbox_dir = base_dir / config.get("inbox_dir", "inbox")
    estado_path = base_dir / config.get("state_file", "estado.json")
    webhook_url = config.get("webhook_url", "")
    timeout = int(config.get("timeout", 90))

    if not webhook_url:
        print("[ERROR] 'webhook_url' no está configurado en config.json.")
        sys.exit(1)

    if not inbox_dir.exists():
        print(f"[AVISO] La carpeta '{inbox_dir}' no existe. Creándola...")
        inbox_dir.mkdir(parents=True, exist_ok=True)

    estado = cargar_estado(estado_path)
    archivos_txt = sorted(inbox_dir.glob("*.txt"))

    if not archivos_txt:
        print("No se encontraron archivos .txt en la carpeta inbox.")
        return

    consultas_pendientes = []
    omitidas = 0
    errores_locales = 0

    for archivo in archivos_txt:
        consulta_id = archivo.stem
        registro_previo = estado.get(consulta_id, {})
        estado_previo = registro_previo.get("status")

        if estado_previo in ("resolved", "needs_review"):
            omitidas += 1
            continue

        try:
            pregunta = archivo.read_text(encoding="utf-8").strip()
        except Exception as e:
            estado[consulta_id] = crear_registro_error(
                consulta_id, f"No se pudo leer el archivo: {e}"
            )
            errores_locales += 1
            continue

        if not pregunta:
            estado[consulta_id] = crear_registro_error(
                consulta_id, "El archivo de consulta está vacío."
            )
            errores_locales += 1
            continue

        consultas_pendientes.append({
            "id": consulta_id,
            "question": pregunta
        })

    print(f"Resumen previo: {len(consultas_pendientes)} pendientes | {omitidas} omitidas | {errores_locales} vacías/error local.")

    if not consultas_pendientes:
        guardar_estado(estado_path, estado)
        print("No hay consultas pendientes para enviar a n8n.")
        return

    print(f"Enviando lote de {len(consultas_pendientes)} consultas a n8n...")
    payload = {"consultas": consultas_pendientes}

    try:
        respuesta_n8n = enviar_lote_n8n(webhook_url, payload, timeout=timeout)
    except urllib.error.HTTPError as e:
        msg = f"Error HTTP {e.code} desde n8n: {e.reason}"
        print(f"[ERROR] {msg}")
        for item in consultas_pendientes:
            estado[item["id"]] = crear_registro_error(item["id"], msg)
        guardar_estado(estado_path, estado)
        return
    except urllib.error.URLError as e:
        msg = f"No se pudo conectar con n8n (¿está encendido Docker?): {e.reason}"
        print(f"[ERROR] {msg}")
        for item in consultas_pendientes:
            estado[item["id"]] = crear_registro_error(item["id"], msg)
        guardar_estado(estado_path, estado)
        return
    except TimeoutError:
        msg = f"Tiempo de espera agotado ({timeout}s) esperando respuesta de n8n."
        print(f"[ERROR] {msg}")
        for item in consultas_pendientes:
            estado[item["id"]] = crear_registro_error(item["id"], msg)
        guardar_estado(estado_path, estado)
        return
    except json.JSONDecodeError as e:
        msg = f"n8n devolvió una respuesta que no es JSON válido: {e}"
        print(f"[ERROR] {msg}")
        for item in consultas_pendientes:
            estado[item["id"]] = crear_registro_error(item["id"], msg)
        guardar_estado(estado_path, estado)
        return
    except Exception as e:
        msg = f"Error inesperado al comunicarse con n8n: {e}"
        print(f"[ERROR] {msg}")
        for item in consultas_pendientes:
            estado[item["id"]] = crear_registro_error(item["id"], msg)
        guardar_estado(estado_path, estado)
        return

    resultados = respuesta_n8n.get("resultados") if isinstance(respuesta_n8n, dict) else None

    if not isinstance(resultados, list):
        msg = "Respuesta de n8n inválida: se esperaba un objeto con la lista 'resultados'."
        print(f"[ERROR] {msg}")
        for item in consultas_pendientes:
            estado[item["id"]] = crear_registro_error(item["id"], msg)
        guardar_estado(estado_path, estado)
        return

    mapa_resultados = {
        r.get("id"): r for r in resultados if isinstance(r, dict) and "id" in r
    }

    conteo = {"resolved": 0, "needs_review": 0, "error": 0}
    for item in consultas_pendientes:
        cid = item["id"]
        validado = validar_respuesta_item(cid, mapa_resultados.get(cid))
        estado[cid] = validado
        conteo[validado["status"]] += 1

    guardar_estado(estado_path, estado)
    print(
        f"Lote finalizado -> Resueltas: {conteo['resolved']} | "
        f"A revisión: {conteo['needs_review']} | Errores: {conteo['error']}"
    )


if __name__ == "__main__":
    main()
