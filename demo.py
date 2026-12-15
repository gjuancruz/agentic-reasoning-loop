import asyncio
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from agente import ROOT, abrir, preguntar


async def demo() -> None:
    hilo = "demo-102"
    traza = []
    with TemporaryDirectory() as carpeta:
        db = Path(carpeta) / "demo.sqlite"
        for pregunta in ["¿Cuántos pedidos tuvo el cliente 102 y cuál fue el total?", "¿Y el último?"]:
            async with abrir(db) as grafo:
                eventos = await preguntar(grafo, hilo, pregunta)
                traza.append({"thread_id": hilo, "usuario": pregunta, "eventos": eventos})
                print(eventos[-1]["contenido"])
    pasos = [e["nombre"] for e in traza[0]["eventos"] if e["rol"] == "tool"]
    assert pasos == ["buscar_pedidos", "consultar_importes"]
    primera, segunda = [t["eventos"][-1]["contenido"].replace(".", "").replace(",", "") for t in traza]
    assert "3" in primera and "14500" in primera
    assert "703" in segunda and "3500" in segunda
    (ROOT / "traza.json").write_text(json.dumps(traza, ensure_ascii=False, indent=2), encoding="utf8")


if __name__ == "__main__":
    asyncio.run(demo())

