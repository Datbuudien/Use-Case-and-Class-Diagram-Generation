"""Requirements writer (W14): clarifying questions and a drafted requirements text for a short request.

It runs the base Qwen3-8B behind the LiteLLM alias `uml-writer`. Its prompts live here, apart from uml_schema.prompts:
the fine-tuned model's prompts stay exactly as in training, and the writer's text reaches that model only as the
requirements of a generate job, after the user has approved it.
"""
