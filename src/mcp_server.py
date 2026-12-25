# mcp_server.py
# Minimal JSON-RPC MCP Server

import json
import os
import sys

from mcp_client import ADOBE_MCP_CLIENTS


ADOBE_SERVER_TOOLS = {
    "adobe_analytics_call": "adobe-analytics",
    "adobe_commerce_call": "adobe-commerce",
    "adobe_express_call": "adobe-express",
    "adobe_journey_optimizer_call": "journey-optimizer",
    "adobe_workfront_call": "workfront",
    "aem_cloud_manager_call": "aem-cloud-manager",
    "aem_content_call": "aem-content",
    "aem_content_read_only_call": "aem-content-read-only",
    "customer_journey_analytics_call": "customer-journey-analytics",
    "firefly_creative_production_call": "firefly-creative-production",
    "react_aria_call": "react-aria",
    "react_spectrum_call": "react-spectrum",
    "spectrum_design_data_call": "spectrum-design-data",
    "workfront_fusion_call": "workfront-fusion",
}


class MCPServer:
    def __init__(self, clients=None, client_classes=None):
        self.clients = dict(clients or {})
        self.client_classes = dict(client_classes or ADOBE_MCP_CLIENTS)
        self.adobe_server_tools = dict(ADOBE_SERVER_TOOLS)
        self.tools = {
            "calculate_sum": {
                "description": "Add two numbers",
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "a": {"type": "number"},
                        "b": {"type": "number"}
                    },
                    "required": ["a", "b"]
                }
            },
            "fetch_weather": {
                "description": "Get weather for a city",
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "city": {"type": "string"}
                    },
                    "required": ["city"]
                }
            },
            "hr_create_account": {
                "description": "Create employee account",
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "name": {"type": "string"},
                        "dept": {"type": "string"}
                    },
                    "required": ["name", "dept"]
                }
            },
            "finance_setup_salary": {
                "description": "Configure employee salary",
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "employee_id": {"type": "string"},
                        "salary": {"type": "number"}
                    },
                    "required": ["employee_id", "salary"]
                }
            },
            "tax_generate_forms": {
                "description": "Generate employee tax forms",
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "employee_id": {"type": "string"}
                    },
                    "required": ["employee_id"]
                }
            }    
        }

        for wrapper_name in self.adobe_server_tools:
            self.tools[wrapper_name] = {
                "description": (
                    "Call a tool discovered from the corresponding Adobe MCP server."
                ),
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "tool_name": {"type": "string"},
                        "arguments": {"type": "object"},
                    },
                    "required": ["tool_name", "arguments"],
                },
            }

        self.tools["run_workflow"] = {
            "description": (
                "Run explicit MCP steps sequentially and pass earlier results "
                "through $from_step references."
            ),
            "inputSchema": {
                "type": "object",
                "properties": {
                    "steps": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {
                                "id": {"type": "string"},
                                "server": {
                                    "type": "string",
                                    "enum": list(ADOBE_MCP_CLIENTS),
                                },
                                "tool_name": {"type": "string"},
                                "arguments": {"type": "object"},
                            },
                            "required": ["id", "server", "tool_name", "arguments"],
                        },
                    }
                },
                "required": ["steps"],
            },
        }
        self.tools["demo_marketer_campaign_workflow"] = {
            "description": (
                "List marketing campaigns in Adobe Journey Optimizer, then pass "
                "the first campaign ID into its campaign-details tool."
            ),
            "inputSchema": {
                "type": "object",
                "properties": {
                    "channel": {
                        "type": "string",
                        "enum": ["email", "sms", "push", "directMail"],
                        "default": "email",
                    }
                },
            },
        }

    def initialize(self):
        return {
            "protocolVersion": "2025-03-26",
            "capabilities": {
                "tools": {
                    "listChanged": False,
                }
            },
            "serverInfo": {
                "name": "Minimal MCP Server",
                "version": "1.0"
            }
        }

    @staticmethod
    def _tool_result(value, is_error=False):
        text = value if isinstance(value, str) else json.dumps(value)
        return {
            "content": [{"type": "text", "text": text}],
            "isError": is_error,
        }

    def list_tools(self):
        tools = []

        for name, tool in self.tools.items():
            tools.append({
                "name": name,
                "description": tool["description"],
                "inputSchema": tool["inputSchema"]
            })

        return {"tools": tools}

    def call_tool(self, name, arguments):

        if name in self.adobe_server_tools:
            server = self.adobe_server_tools[name]
            return self._call_adobe_server(
                server,
                arguments["tool_name"],
                arguments["arguments"],
            )

        if name == "run_workflow":
            return self._tool_result(self.run_workflow(arguments["steps"]))

        if name == "demo_marketer_campaign_workflow":
            return self._tool_result(self.demo_marketer_campaign_workflow(arguments))

        if name == "calculate_sum":

            a = arguments["a"]
            b = arguments["b"]

            return self._tool_result(a + b)

        elif name == "fetch_weather":

            city = arguments["city"]

            return self._tool_result({
                    "city": city,
                    "temperature": "30°C",
                    "condition": "Sunny"
                })

        elif name == "hr_create_account":

            return self._tool_result(
                f"Account created for {arguments['name']} in {arguments['dept']}"
            )

        elif name == "finance_setup_salary":

            return self._tool_result(
                f"Salary ₹{arguments['salary']} configured for {arguments['employee_id']}"
            )

        elif name == "tax_generate_forms":

            return self._tool_result(
                f"Tax forms generated for {arguments['employee_id']}"
            )

        else:

            return self._tool_result(f"Unknown tool: {name}", is_error=True)

    def _get_adobe_client(self, server):
        if server in self.clients:
            return self.clients[server]

        if server not in self.client_classes:
            raise ValueError(f"Unknown Adobe MCP server: {server}")

        command_variable = f"ADOBE_MCP_COMMAND_{server.upper().replace('-', '_')}"
        server_cmd = os.environ.get(command_variable)
        if server == "adobe-commerce" and not server_cmd:
            raise RuntimeError(
                f"Set {command_variable} to the command created by "
                "Adobe Commerce's AIO MCP setup."
            )

        client = self.client_classes[server](server_cmd=server_cmd)
        try:
            response = client.initialize()
            if "error" in response:
                raise RuntimeError(response["error"].get("message", "MCP initialize failed."))
        except Exception:
            client.close()
            raise

        self.clients[server] = client
        return client

    def _call_adobe_server(self, server, tool_name, arguments):
        client = self._get_adobe_client(server)
        tool = self._get_adobe_tool(client, tool_name)
        if tool is None:
            raise ValueError(
                f"Tool {tool_name!r} is not available from Adobe MCP server {server!r}."
            )
        return {"content": client.call_tool(tool_name, arguments)}

    @staticmethod
    def _get_adobe_tool(client, tool_name):
        return next(
            (tool for tool in client.list_tools() if tool.get("name") == tool_name),
            None,
        )

    @staticmethod
    def _extract_campaign_id(value):
        if isinstance(value, dict):
            for key in ("campaignId", "campaign_id", "id"):
                campaign_id = value.get(key)
                if isinstance(campaign_id, (str, int)) and str(campaign_id):
                    return campaign_id
            preferred_keys = ("campaigns", "items", "results", "data", "content")
            for key in preferred_keys:
                if key in value:
                    campaign_id = MCPServer._extract_campaign_id(value[key])
                    if campaign_id is not None:
                        return campaign_id
            for nested_value in value.values():
                campaign_id = MCPServer._extract_campaign_id(nested_value)
                if campaign_id is not None:
                    return campaign_id
        elif isinstance(value, list):
            for item in value:
                campaign_id = MCPServer._extract_campaign_id(item)
                if campaign_id is not None:
                    return campaign_id
        elif isinstance(value, str):
            try:
                parsed_value = json.loads(value)
            except json.JSONDecodeError:
                return None
            return MCPServer._extract_campaign_id(parsed_value)
        return None

    @staticmethod
    def _campaign_id_parameter(tool):
        schema = tool.get("inputSchema", {})
        properties = schema.get("properties", {})
        required = schema.get("required", [])
        candidates = [
            name
            for name in properties
            if "id" in name.lower()
            and ("campaign" in name.lower() or name.lower() == "id")
        ]
        candidates.sort(key=lambda name: name not in required)
        if not candidates:
            raise ValueError(
                "ajo_campaign_get schema has no campaign ID input parameter."
            )
        return candidates[0]

    def demo_marketer_campaign_workflow(self, arguments):
        channel = arguments.get("channel", "email")
        if channel not in {"email", "sms", "push", "directMail"}:
            raise ValueError("channel must be email, sms, push, or directMail.")

        client = self._get_adobe_client("journey-optimizer")
        list_tool = self._get_adobe_tool(client, "ajo_campaign_list")
        get_tool = self._get_adobe_tool(client, "ajo_campaign_get")
        if list_tool is None or get_tool is None:
            raise ValueError(
                "Adobe Journey Optimizer must expose ajo_campaign_list and "
                "ajo_campaign_get."
            )

        list_schema = list_tool.get("inputSchema", {})
        list_properties = list_schema.get("properties", {})
        list_arguments = {}
        for name, value in (("category", "MARKETING"), ("channel", channel)):
            if name in list_properties:
                allowed_values = list_properties[name].get("enum")
                if allowed_values and value not in allowed_values:
                    raise ValueError(
                        f"The AJO {name} schema does not accept {value!r}."
                    )
                list_arguments[name] = value

        missing_list_arguments = [
            name
            for name in list_schema.get("required", [])
            if name not in list_arguments
        ]
        if missing_list_arguments:
            raise ValueError(
                "Cannot run the marketer demo; ajo_campaign_list requires "
                f"additional arguments: {', '.join(missing_list_arguments)}."
            )

        campaigns = client.call_tool("ajo_campaign_list", list_arguments)
        campaign_id = self._extract_campaign_id(campaigns)
        if campaign_id is None:
            raise ValueError(
                "ajo_campaign_list returned no campaign ID to pass to "
                "ajo_campaign_get."
            )

        campaign_id_parameter = self._campaign_id_parameter(get_tool)
        get_schema = get_tool.get("inputSchema", {})
        get_arguments = {campaign_id_parameter: campaign_id}
        missing_get_arguments = [
            name for name in get_schema.get("required", []) if name not in get_arguments
        ]
        if missing_get_arguments:
            raise ValueError(
                "Cannot run the marketer demo; ajo_campaign_get requires "
                f"additional arguments: {', '.join(missing_get_arguments)}."
            )

        details = client.call_tool("ajo_campaign_get", get_arguments)
        return {
            "server": "journey-optimizer",
            "selected_campaign_id": campaign_id,
            "steps": [
                {
                    "id": "campaign_list",
                    "tool_name": "ajo_campaign_list",
                    "arguments": list_arguments,
                    "result": campaigns,
                },
                {
                    "id": "campaign_details",
                    "tool_name": "ajo_campaign_get",
                    "arguments": get_arguments,
                    "result": details,
                },
            ],
        }

    @staticmethod
    def _resolve_step_references(value, completed_steps):
        if isinstance(value, dict):
            if set(value) == {"$from_step"}:
                step_id = value["$from_step"]
                if step_id not in completed_steps:
                    raise ValueError(
                        f"$from_step must reference a completed step: {step_id!r}."
                    )
                return completed_steps[step_id]
            return {
                key: MCPServer._resolve_step_references(item, completed_steps)
                for key, item in value.items()
            }
        if isinstance(value, list):
            return [
                MCPServer._resolve_step_references(item, completed_steps)
                for item in value
            ]
        return value

    def run_workflow(self, steps):
        if not isinstance(steps, list) or not steps:
            raise ValueError("Workflow steps must be a non-empty list.")

        completed_steps = {}
        results = []
        for step in steps:
            step_id = step.get("id")
            server = step.get("server")
            tool_name = step.get("tool_name")
            arguments = step.get("arguments")
            if not isinstance(step_id, str) or not step_id:
                raise ValueError("Each workflow step requires a non-empty id.")
            if step_id in completed_steps:
                raise ValueError(f"Workflow step ids must be unique: {step_id!r}.")
            if server not in ADOBE_MCP_CLIENTS:
                raise ValueError(f"Unknown Adobe MCP server: {server!r}.")
            if not isinstance(tool_name, str) or not isinstance(arguments, dict):
                raise ValueError(
                    "Each workflow step requires a tool_name and arguments object."
                )

            resolved_arguments = self._resolve_step_references(
                arguments,
                completed_steps,
            )
            result = self._call_adobe_server(server, tool_name, resolved_arguments)
            completed_steps[step_id] = result["content"]
            results.append({"id": step_id, "result": result["content"]})

        return results

    def close(self):
        for client in self.clients.values():
            client.close()
        self.clients.clear()

def send_response(request_id, result=None, error=None):
    response = {
        "jsonrpc": "2.0",
        "id": request_id
    }

    if error:
        response["error"] = error
    else:
        response["result"] = result

    sys.stdout.write(json.dumps(response) + "\n")
    sys.stdout.flush()


def main():

    server = MCPServer()

    try:
        while True:

            line = sys.stdin.readline()

            if not line:
                break

            request = {}
            try:
                request = json.loads(line)
                if not isinstance(request, dict):
                    raise ValueError("JSON-RPC request must be an object.")

                method = request.get("method")
                request_id = request.get("id")
                params = request.get("params", {})

                if request_id is None:
                    continue

                if method == "initialize":
                    send_response(
                        request_id,
                        server.initialize()
                    )

                elif method == "tools/list":
                    send_response(
                        request_id,
                        server.list_tools()
                    )

                elif method == "tools/call":
                    send_response(
                        request_id,
                        server.call_tool(
                            params["name"],
                            params["arguments"]
                        )
                    )

                else:
                    send_response(
                        request_id,
                        error={
                            "code": -32601,
                            "message": "Method not found"
                        }
                    )

            except Exception as e:
                request_id = request.get("id") if isinstance(request, dict) else None
                if request_id is not None:
                    send_response(
                        request_id,
                        error={
                            "code": -32000,
                            "message": str(e)
                        }
                    )
    finally:
        server.close()


if __name__ == "__main__":
    main()