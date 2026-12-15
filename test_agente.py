import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import IsolatedAsyncioTestCase
from unittest.mock import MagicMock

from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from langchain_core.runnables import RunnableLambda

from agente import ROOT, abrir, preguntar


def simular(mensajes: list) -> AIMessage:
    """Doble local del modelo para probar el protocolo sin consumir la API."""
    ultimo = mensajes[-1]
    if isinstance(ultimo, HumanMessage):
        if ultimo.content == "¿Y el último?":
            datos = [json.loads(m.content) for m in mensajes if isinstance(m, ToolMessage)]
            if not datos:
                return AIMessage(content="¿De qué cliente?")
            pedido = datos[0]["pedidos"][-1]
            monto = datos[1]["importes"][str(pedido)]
            return AIMessage(content=f"El último fue el {pedido} por ${monto:,}.".replace(",", "."))
        cliente = int(ultimo.content.split()[-1].rstrip("?"))
        return AIMessage(content="", tool_calls=[
            {"name": "buscar_pedidos", "args": {"cliente_id": cliente}, "id": "consulta"}
        ])
    datos = json.loads(ultimo.content)
    if "error" in datos:
        return AIMessage(content="¿Podés confirmar el ID del cliente?")
    if "pedidos" in datos:
        return AIMessage(content="", tool_calls=[
            {"name": "consultar_importes", "args": {"pedido_ids": datos["pedidos"]}, "id": "suma"}
        ])
    cantidad = len(datos["importes"])
    return AIMessage(content=f"Tuvo {cantidad} pedidos por un total de ${datos['total']:,}.".replace(",", "."))


class Prueba(IsolatedAsyncioTestCase):
    async def test_ciclo(self) -> None:
        modelo = MagicMock()
        modelo.bind_tools.return_value = RunnableLambda(simular)
        traza = {"modelo": "simulado local", "turnos": []}
        with TemporaryDirectory() as carpeta:
            db = Path(carpeta) / "test.sqlite"
            for hilo, pregunta, esperado in [
                ("a", "¿Cuántos pedidos y qué total tuvo el cliente 102?", "3 pedidos por un total de $14.500"),
                ("a", "¿Y el último?", "703 por $3.500"),
                ("b", "¿Y el último?", "¿De qué cliente?"),
                ("b", "¿Cuántos pedidos tuvo el cliente 999?", "confirmar"),
            ]:
                async with abrir(db, modelo) as grafo:
                    eventos = await preguntar(grafo, hilo, pregunta)
                    self.assertIn(esperado, eventos[-1]["contenido"])
                    traza["turnos"].append({"thread_id": hilo, "usuario": pregunta, "eventos": eventos})
            pasos = [e["nombre"] for e in traza["turnos"][0]["eventos"] if e["rol"] == "tool"]
            self.assertEqual(pasos, ["buscar_pedidos", "consultar_importes"])
            async with abrir(db, modelo) as grafo:
                for _ in range(9):
                    await preguntar(grafo, "c", "¿Y el último?")
                estado = await grafo.aget_state({"configurable": {"thread_id": "c"}})
                self.assertEqual(len(estado.values["messages"]), 16)
        (ROOT / "traza-local.json").write_text(json.dumps(traza, ensure_ascii=False, indent=2), encoding="utf8")


