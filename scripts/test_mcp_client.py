"""Prueba de extremo a extremo del servidor MCP mediante un cliente real.

Uso: .venv313\\Scripts\\python.exe scripts\\test_mcp_client.py
"""
import asyncio
import json
import os
import sys

from mcp import ClientSession
from mcp.client.stdio import StdioServerParameters, stdio_client


async def main():
    project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    params = StdioServerParameters(
        command=sys.executable,
        args=["-m", "mcp_server.server"],
        cwd=project_root,
        env={**os.environ, "PYTHONIOENCODING": "utf-8"},
    )
    async with stdio_client(params) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            tools = await session.list_tools()
            names = [tool.name for tool in tools.tools]
            print("Herramientas anunciadas:", names)
            assert "configurar_modelo" in names
            assert "ejecutar_simulacion" in names

            created = await session.call_tool(
                "configurar_modelo",
                {"workers": [{"action": "create", "name": "MCP temporal", "skill_level": 2}]},
            )
            created_data = json.loads(created.content[0].text)
            assert created_data["ok"], created_data
            temporal = next(
                worker for worker in created_data["config"]["workers"]
                if worker["name"] == "MCP temporal"
            )

            executed = await session.call_tool(
                "ejecutar_simulacion", {"duration_minutes": 240, "scenario": "inicial"}
            )
            executed_data = json.loads(executed.content[0].text)
            assert executed_data["ok"], executed_data
            assert executed_data["results"]["completed"] > 0
            print(
                "Simulación MCP:",
                executed_data["results"]["completed"],
                "tareas terminadas, espera media",
                executed_data["results"]["avg_wait_minutes"],
                "min",
            )

            queried = await session.call_tool(
                "consultar_resultados", {"scenario": "inicial", "limit": 1}
            )
            queried_data = json.loads(queried.content[0].text)
            assert queried_data["ok"] and queried_data["count"] >= 1, queried_data

            validated = await session.call_tool("validar_modelo", {})
            validated_data = json.loads(validated.content[0].text)
            assert validated_data["ok"], validated_data

            await session.call_tool(
                "configurar_modelo",
                {"workers": [{"action": "delete", "id": temporal["id"]}]},
            )
            print("Prueba MCP de extremo a extremo: OK")


if __name__ == "__main__":
    asyncio.run(main())
