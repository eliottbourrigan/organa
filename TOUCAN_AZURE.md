Toucan se connecte à un déploiement Azure OpenAI via le SDK Python `AzureOpenAI` et l’API **Chat Completions** en streaming ; ses tools sont des définitions de **function calling OpenAI/Azure** (`{"type":"function","function":{...}}`) envoyées dans `tools=`, puis Toucan exécute localement les `tool_calls` retournés par le modèle.

```python
client = AzureOpenAI(
    azure_endpoint=AZURE_OPENAI_ENDPOINT,
    api_key=AZURE_OPENAI_API_KEY,
    api_version="2025-01-01-preview",
)

stream = client.chat.completions.create(
    model=AZURE_OPENAI_DEPLOYMENT_NAME,  # nom du deployment Azure
    messages=messages,
    tools=[{
        "type": "function",
        "function": {
            "name": "imagino__get_campaigns",
            "description": "Liste les campagnes Imagino.",
            "parameters": {
                "type": "object",
                "properties": {"limit": {"type": "integer"}},
            },
        },
    }],
    stream=True,
    stream_options={"include_usage": True},
)
```

Ce ne sont donc pas les tools hébergés/exécutés par Foundry : Azure ne fait ici que sélectionner et sérialiser l’appel de function ; Toucan garde l’exécution, les credentials, les approvals et les artefacts côté serveur.
