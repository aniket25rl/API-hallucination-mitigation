import botocore.session
from typing import Dict, List
from dataclasses import dataclass, asdict
import json
import re

def camel_to_snake(name: str) -> str:
    s1 = re.sub(r"(.)([A-Z][a-z]+)", r"\1_\2", name)
    s2 = re.sub(r"([a-z0-9])([A-Z])", r"\1_\2", s1)
    return s2.lower()

@dataclass
class AwsOperationSpec:
    service: str
    operation: str
    required_params: List[str]
    optional_params: List[str]

    def to_dict(self):
        return asdict(self)


def build_aws_index(services: List[str]) -> Dict[str, AwsOperationSpec]:
    session = botocore.session.get_session()
    aws_index = {}

    for service in services:
        service_model = session.get_service_model(service)

        for operation_name in service_model.operation_names:
            operation_model = service_model.operation_model(operation_name)

            input_shape = operation_model.input_shape
            required = []
            optional = []

            if input_shape is not None:
                for name, member in input_shape.members.items():
                    if name in input_shape.required_members:
                        required.append(name)
                    else:
                        optional.append(name)

            # api_key = f"{service}.{operation_name[0].lower()}{operation_name[1:]}"
            method_name = camel_to_snake(operation_name)
            api_key = f"{service}.{method_name}"
            aws_index[api_key] = AwsOperationSpec(
                service=service,
                operation=operation_name,
                required_params=required,
                optional_params=optional,
            )

    return aws_index


def save_index(index: Dict[str, AwsOperationSpec], path: str):
    serializable = {k: v.to_dict() for k, v in index.items()}
    with open(path, "w") as f:
        json.dump(serializable, f, indent=2)