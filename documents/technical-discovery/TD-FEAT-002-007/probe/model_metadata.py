import importlib.metadata
import json
import os

os.environ.setdefault("LITELLM_LOCAL_MODEL_COST_MAP", "True")
import litellm


def safe_model_info(model: str) -> dict[str, object]:
    try:
        info = litellm.get_model_info(model)
    except Exception as error:
        return {
            "status": "unmapped",
            "error_type": type(error).__name__,
        }
    selected_keys = (
        "key",
        "litellm_provider",
        "mode",
        "max_input_tokens",
        "max_output_tokens",
        "input_cost_per_token",
        "output_cost_per_token",
        "supported_openai_params",
        "supports_function_calling",
        "supports_native_structured_output",
        "supports_reasoning",
    )
    return {
        "status": "mapped",
        "info": {key: info.get(key) for key in selected_keys},
    }


print(
    json.dumps(
        {
            "litellm_version": importlib.metadata.version("litellm"),
            "local_model_cost_map": True,
            "models": {
                model: safe_model_info(model)
                for model in ("zai/glm-5", "zai/glm-5.1")
            },
        },
        indent=2,
        sort_keys=True,
    )
)
