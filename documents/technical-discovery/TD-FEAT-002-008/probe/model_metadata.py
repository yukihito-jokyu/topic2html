import importlib.metadata
import json
import os

os.environ.setdefault("LITELLM_LOCAL_MODEL_COST_MAP", "True")
import litellm


def inspect(model: str) -> dict[str, object]:
    try:
        info = litellm.get_model_info(model)
    except Exception as error:
        return {"status": "unmapped", "error_type": type(error).__name__}
    return {
        "status": "mapped",
        "max_input_tokens": info.get("max_input_tokens"),
        "max_output_tokens": info.get("max_output_tokens"),
        "supported_openai_params": info.get("supported_openai_params"),
    }


print(
    json.dumps(
        {
            "litellm_version": importlib.metadata.version("litellm"),
            "models": {
                model: inspect(model)
                for model in (
                    "zai/glm-5.3",
                    "zai/glm-5-turbo",
                    "zai/glm-4.7",
                    "zai/glm-5.1",
                    "zai/glm-5",
                )
            },
        },
        indent=2,
        sort_keys=True,
    )
)
