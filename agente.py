import argparse
import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from dotenv import load_dotenv
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import HumanMessage, RemoveMessage, SystemMessage
from langchain_core.tools import tool
from langchain_openai import ChatOpenAI
from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver
from langgraph.graph import START, MessagesState, StateGraph
from langgraph.graph.state import CompiledStateGraph
from langgraph.prebuilt import ToolNode, tools_condition

ROOT = Path(__file__).resolve().parent
PEDIDOS = {102: [701, 702, 703], 103: [704], 104: []}
IMPORTES = {701: 5000, 702: 6000, 703: 3500, 704: 800}
LIMITE = 10


@tool
async def buscar_pedidos(cliente_id: int) -> dict[str, Any]:
    """Consultá el registro local por ID numérico de cliente para contar pedidos,
    identificar el último o conseguir sus IDs antes de calcular importes.
    Devuelve IDs del más antiguo al más reciente. Una lista vacía indica cero
    pedidos. Un cliente desconocido requiere confirmar el ID con el usuario.
    Esta consulta no incluye importes.
    """
    if cliente_id not in PEDIDOS:
        return {"error": "Cliente desconocido. Confirmá el ID con el usuario."}
    return {"cliente_id": cliente_id, "pedidos": PEDIDOS[cliente_id]}


@tool
async def consultar_importes(pedido_ids: list[int]) -> dict[str, Any]:
    """Obtené los importes individuales y la suma en pesos de pedidos confirmados.
    Usá los IDs devueltos por buscar_pedidos, nunca el ID del cliente.
    Para el total enviá toda la lista una sola vez. Para un pedido puntual
    enviá solo su ID dentro de una lista. Si hay IDs inválidos o repetidos,
    corregí la selección antes de reintentar. No se calculan totales parciales.
    """
    if len(set(pedido_ids)) != len(pedido_ids) or set(pedido_ids) - IMPORTES.keys():
        return {"error": "IDs desconocidos o repetidos. Revisá la lista original."}
    valores = {i: IMPORTES[i] for i in pedido_ids}
    return {"importes": valores, "total": sum(valores.values())}


TOOLS = [buscar_pedidos, consultar_importes]
PROMPT = SystemMessage(content="""Respondé en español y de forma breve.
Para datos de pedidos usá las herramientas o resultados ya verificados del hilo.
No inventes IDs ni calcules montos sin consultar importes. Si falta un dato,
buscalo con otra consulta o pedí aclaración. Ante errores reintentá una vez
con argumentos corregidos si hay evidencia suficiente. Si no, pedí aclaración.
Para el último pedido indicá su ID y monto. Expresá pesos con punto de miles.""")


class Estado(MessagesState):
    pass


def construir(modelo: BaseChatModel, memoria: AsyncSqliteSaver) -> CompiledStateGraph:
    asistente = modelo.bind_tools(TOOLS)

    async def responder(state: Estado) -> dict[str, Any]:
        mensajes = state["messages"]
        # Conservar turnos completos para no separar llamadas de sus resultados.
        turnos = [i for i, m in enumerate(mensajes) if isinstance(m, HumanMessage)]
        corte = turnos[-8] if len(turnos) > 8 else 0
        respuesta = await asistente.ainvoke([PROMPT, *mensajes[corte:]])
        borrar = [RemoveMessage(id=m.id) for m in mensajes[:corte] if m.id]
        return {"messages": [*borrar, respuesta]}

    grafo = StateGraph(Estado)
    grafo.add_node("modelo", responder)
    grafo.add_node("tools", ToolNode(TOOLS, handle_tool_errors=True))
    grafo.add_edge(START, "modelo")
    grafo.add_conditional_edges("modelo", tools_condition)
    grafo.add_edge("tools", "modelo")
    return grafo.compile(checkpointer=memoria)


@asynccontextmanager
async def abrir(db: Path, modelo: BaseChatModel | None = None) -> AsyncIterator[CompiledStateGraph]:
    load_dotenv(ROOT / ".env")
    async with AsyncSqliteSaver.from_conn_string(str(db)) as memoria:
        yield construir(modelo or ChatOpenAI(model="gpt-4.1-mini", temperature=0), memoria)


async def preguntar(grafo: CompiledStateGraph, hilo: str, texto: str) -> list[dict[str, Any]]:
    if not hilo.strip() or not texto.strip():
        raise ValueError("El hilo y la consulta son obligatorios")
    eventos: list[dict[str, Any]] = []
    async for paso in grafo.astream(
        {"messages": [HumanMessage(content=texto)]},
        config={"configurable": {"thread_id": hilo}, "recursion_limit": LIMITE},
        stream_mode="updates",
    ):
        for cambio in paso.values():
            for m in cambio["messages"]:
                if not isinstance(m, RemoveMessage):
                    eventos.append({"rol": m.type, "nombre": m.name, "contenido": m.content,
                                    "llamadas": getattr(m, "tool_calls", [])})
    return eventos


async def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--thread-id", required=True)
    parser.add_argument("pregunta")
    args = parser.parse_args()
    async with abrir(ROOT / "memoria.sqlite") as grafo:
        eventos = await preguntar(grafo, args.thread_id, args.pregunta)
        print(eventos[-1]["contenido"])


if __name__ == "__main__":
    asyncio.run(main())

