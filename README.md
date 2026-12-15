# Agente de pedidos con memoria persistente

Python 3.12+. Probado con Python 3.14.3. Desde PowerShell en la carpeta del proyecto, si necesitás recrear el entorno, ejecutá

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

## Prueba sin credenciales

```powershell
.\.venv\Scripts\python.exe -m unittest -v
```

Genera traza-local.json con un doble del modelo. Ejecuta el grafo y las herramientas reales sobre datos ficticios, reabre SQLite entre turnos y comprueba aislamiento, aclaración ante un cliente inexistente y recorte de contexto. La selección autónoma del modelo se prueba con la demo en línea.

## OpenAI

Definí OPENAI_API_KEY en el entorno o en un archivo .env siguiendo .env.example. Las consultas usan gpt-4.1-mini y consumen saldo de la API.

```powershell
.\.venv\Scripts\python.exe demo.py
.\.venv\Scripts\python.exe agente.py --thread-id ventas "¿Cuántos pedidos tuvo el cliente 102 y cuál fue el total?"
.\.venv\Scripts\python.exe agente.py --thread-id ventas "¿Y el último?"
```

La demo usa una base temporal y guarda traza.json si verifica ambas consultas. La CLI conserva memoria.sqlite entre procesos. Usá un thread_id distinto por conversación.

## Flujo

Estado hereda de MessagesState y usa su reducer add_messages. El modelo recibe los contratos con bind_tools. tools_condition termina el turno o pasa a ToolNode, que devuelve los resultados al modelo. buscar_pedidos entrega IDs ordenados y consultar_importes obtiene montos y suma. El límite es de 10 pasos por consulta.

AsyncSqliteSaver es la variante asíncrona de SqliteSaver. Se mantienen ocho turnos completos en el estado activo. Los checkpoints históricos pueden seguir ocupando espacio en disco. Las trazas registran llamadas, resultados y respuestas visibles.

