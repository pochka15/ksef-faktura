"""drf-spectacular's pydantic support always describes models as output; request bodies are described as input
here, so fields with defaults are optional in the generated TypeScript."""

from drf_spectacular.contrib.pydantic import PydanticExtension
from drf_spectacular.plumbing import ResolvedComponent
from pydantic.json_schema import model_json_schema


class PydanticRequests(PydanticExtension):
    priority = 1

    def get_name(self, auto_schema, direction):
        name = super().get_name(auto_schema, direction)
        return f"{name}Input" if direction == "request" else name

    def map_serializer(self, auto_schema, direction):
        if direction != "request":
            return super().map_serializer(auto_schema, direction)
        schema = model_json_schema(
            self.target, ref_template="#/components/schemas/{model}Input", mode="validation"
        )
        for name, sub in schema.pop("$defs", {}).items():
            auto_schema.registry.register_on_missing(
                ResolvedComponent(
                    name=f"{name}Input", type=ResolvedComponent.SCHEMA, object=f"{name}Input", schema=sub
                )
            )
        return schema
