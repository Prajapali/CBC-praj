import os
import json
from dotenv import load_dotenv

# Add references
# Add references
from azure.ai.projects import AIProjectClient
from azure.identity import DefaultAzureCredential
from azure.ai.projects.models import PromptAgentDefinition, FunctionTool
from openai.types.responses.response_input_param import FunctionCallOutput, ResponseInputParam
from functions import next_visible_event, calculate_observation_cost, generate_observation_report


def main(): 
    # Clear the console
    os.system('cls' if os.name=='nt' else 'clear')

    # Load environment variables from .env file
    load_dotenv()
    project_endpoint = os.getenv("PROJECT_ENDPOINT")
    model_deployment = os.getenv("MODEL_DEPLOYMENT_NAME")

    # Connect to the project client
    # Connect to the project client
    with (
        DefaultAzureCredential() as credential,
        AIProjectClient(endpoint=project_endpoint, credential=credential) as project_client,
        project_client.get_openai_client() as openai_client,
    ):
    

        # Define the event function tool
        # Define the event function tool
        event_tool = FunctionTool(
            name="next_visible_event",
            description="Get the next visible event in a given location.",
            parameters={
                "type": "object",
                "properties": {
                    "location": {
                        "type": "string",
                        "description": "continent to find the next visible event in (e.g. 'north_america', 'south_america', 'australia')",
                    },
                },
                "required": ["location"],
                "additionalProperties": False,
            },
            strict=True,
        )
        

        # Define the observation cost function tool
        # Define the observation cost function tool
        cost_tool = FunctionTool(
            name="calculate_observation_cost",
            description="Calculate the cost of an observation based on the telescope tier, number of hours, and priority level.",
            parameters={
                "type": "object",
                "properties": {
                    "telescope_tier": {
                        "type": "string",
                        "description": "the tier of the telescope (e.g. 'standard', 'advanced', 'premium')",
                    },
                    "hours": {
                        "type": "number",
                        "description": "the number of hours for the observation",
                    },
                    "priority": {
                        "type": "string",
                        "description": "the priority level of the observation (e.g. 'low', 'normal', 'high')",
                    },
                },
                "required": ["telescope_tier", "hours", "priority"],
                "additionalProperties": False,
            },
            strict=True,
        )
        

        # Define the observation report generation function tool
        # Define the observation report generation function tool
        report_tool = FunctionTool(
            name="generate_observation_report",
            description="Generate a report summarizing an astronomical observation",
            parameters={
                "type": "object",
                "properties": {
                    "event_name": {
                        "type": "string",
                        "description": "the name of the astronomical event being observed",
                    },
                    "location": {
                        "type": "string",
                        "description": "the location of the observer",
                    },
                    "telescope_tier": {
                        "type": "string",
                        "description": "the tier of the telescope used for the observation (e.g. 'standard', 'advanced', 'premium')",
                    },
                    "hours": {
                        "type": "number",
                        "description": "the number of hours the telescope was used for the observation",
                    },
                    "priority": {
                        "type": "string",
                        "description": "the priority level of the observation (e.g. 'low', 'normal', 'high')",
                    },
                    "observer_name": {
                        "type": "string",
                        "description": "the name of the person who conducted the observation",
                    },                   
                },
                "required": ["event_name", "location", "telescope_tier", "hours", "priority", "observer_name"],
                "additionalProperties": False,
            },
            strict=True,
        )
        

        # Create a new agent with the function tools
        # Create a new agent with the function tools
        agent = project_client.agents.create_version(
            agent_name="astronomy-agent",
            definition=PromptAgentDefinition(
                model=model_deployment,
                instructions=
                    """You are an astronomy observations assistant that helps users find 
                    information about astronomical events and calculate telescope rental costs. 
                    Use the available tools to assist users with their inquiries.""",
                tools=[event_tool, cost_tool, report_tool],
            ),
        )
        
        
        # Create a thread for the chat session
        # Create a thread for the chat session
      
        # Create a conversation
        conversation = openai_client.conversations.create()

        print("Conversation created:", conversation.id)

        while True:

            print("\nEnter a prompt for the astronomy agent. Use 'quit' to exit.")

            user_input = input("USER: ").strip()

            if user_input.lower() == "quit":
                break

            if not user_input:
                continue

            input_list: ResponseInputParam = []

            # Submit the user message
            openai_client.conversations.items.create(
                conversation_id=conversation.id,
                items=[
                    {
                        "type": "message",
                        "role": "user",
                        "content": user_input
                    }
                ],
            )

            print("[DEBUG] User message submitted")

            # Invoke the agent
            response = openai_client.responses.create(
                conversation=conversation.id,
                extra_body={
                    "agent_reference": {
                        "name": agent.name,
                        "type": "agent_reference"
                    }
                },
                input=input_list,
            )

            # Process function calls
            for round_number in range(10):

                print("[DEBUG] Response status:", response.status)

                if response.status != "completed":
                    print("Response error:", response.error)
                    print("Incomplete details:", response.incomplete_details)
                    break

                input_list = []

                for item in response.output:

                    print("[DEBUG] Output type:", item.type)

                    if item.type == "function_call":

                        arguments = json.loads(item.arguments)

                        print("[DEBUG] Function:", item.name)
                        print("[DEBUG] Arguments:", arguments)

                        if item.name == "next_visible_event":
                            result = next_visible_event(**arguments)

                        elif item.name == "calculate_observation_cost":
                            result = calculate_observation_cost(**arguments)

                        elif item.name == "generate_observation_report":
                            result = generate_observation_report(**arguments)

                        else:
                            result = json.dumps({
                                "error": "Unknown function"
                            })

                        print("[DEBUG] Function result:", result)

                        input_list.append(
                            FunctionCallOutput(
                                type="function_call_output",
                                call_id=item.call_id,
                                output=result,
                            )
                        )

                # No more function calls
                if not input_list:
                    break

                # Return function outputs to the agent
                response = openai_client.responses.create(
                    conversation=conversation.id,
                    input=input_list,
                    extra_body={
                        "agent_reference": {
                            "name": agent.name,
                            "type": "agent_reference"
                        }
                    },
                )

            # Display the final response
            print("AGENT:", response.output_text)

            if not response.output_text:
                print("[DEBUG] Raw response:", response.model_dump_json(indent=2))

        # Delete the agent when done
        project_client.agents.delete_version(
            agent_name=agent.name,
            agent_version=agent.version
        )

        print("Deleted agent.")

        

if __name__ == '__main__': 
    main()