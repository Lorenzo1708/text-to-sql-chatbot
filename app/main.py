import os
from typing import Literal

import gradio as gr
import sqlalchemy
from google.genai.types import GenerateContentConfig
from llama_index.core import SQLDatabase
from llama_index.core.llms import ChatMessage
from llama_index.core.tools import QueryEngineTool
from llama_index.core.query_engine import NLSQLTableQueryEngine
from llama_index.embeddings.google_genai import GoogleGenAIEmbedding
from llama_index.llms.google_genai import GoogleGenAI


def _chat(
    message: str,
    history: list[dict[str, str | None]],
    model: Literal["gemini-2.5-flash", "gemini-2.5-pro"],
) -> str | None:
    tables = ["uber_ride_analytics_dataset_2024"]

    with open(
        "./app/prompts/generate_content_config_system_instruction.md", encoding="utf-8"
    ) as generate_content_config_system_instruction_file:
        llm = GoogleGenAI(
            model,
            generation_config=GenerateContentConfig(
                system_instruction="".join(
                    generate_content_config_system_instruction_file.readlines()
                )
            ),
        )

    with open(
        "./app/prompts/query_engine_tool_description.md", encoding="utf-8"
    ) as query_engine_tool_description_file:
        tools = [
            QueryEngineTool.from_defaults(
                NLSQLTableQueryEngine(
                    SQLDatabase(
                        sqlalchemy.create_engine(
                            "bigquery://text-to-sql-chatbot-170800/uber_data_analytics_dashboard"
                        ),
                        include_tables=tables,
                    ),
                    llm,
                    tables=tables,
                    embed_model=GoogleGenAIEmbedding(),
                    verbose=True,
                ),
                "text_to_sql",
                "".join(query_engine_tool_description_file.readlines()),
            )
        ]

    chat_history = [
        ChatMessage(message["content"], role=message["role"]) for message in history
    ] + [ChatMessage(message, role="user")]

    response = llm.chat_with_tools(tools, chat_history=chat_history)

    tool_calls = llm.get_tool_calls_from_response(response, False)

    if not tool_calls:
        return response.message.content

    max_tool_calls = 2

    while tool_calls:
        chat_history.append(response.message)

        for tool in tools:
            for tool_call in tool_calls:
                if tool.metadata.name == tool_call.tool_name:
                    chat_history.append(
                        ChatMessage(
                            tool.call(**tool_call.tool_kwargs).content,
                            role="tool",
                            additional_kwargs={"tool_call_id": tool_call.tool_id},
                        )
                    )

                    max_tool_calls -= 1

                response = llm.chat_with_tools(tools, chat_history=chat_history)

                tool_calls = llm.get_tool_calls_from_response(response, False)

                if tool_calls and max_tool_calls <= 0:
                    raise Exception("Max tool calls.")

    return response.message.content


def chat(
    message: str,
    history: list[dict[str, str | None]],
    model: Literal["gemini-2.5-flash", "gemini-2.5-pro"],
) -> str | None:
    try:
        return _chat(message, history, model)
    except Exception:
        return "Error."


chat_interface = gr.ChatInterface(
    chat,
    type="messages",
    additional_inputs=[gr.Dropdown(["gemini-2.5-flash", "gemini-2.5-pro"])],
    save_history=True,
)
chat_interface.saved_conversations.secret = "secret"

username = os.getenv("USERNAME")
password = os.getenv("PASSWORD")

if not (username and password):
    raise Exception("Missing USERNAME and/or PASSWORD environment variable(s).")

chat_interface.launch(auth=(username, password))
