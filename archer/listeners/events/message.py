import json
import logging

from slack_bolt import BoltContext, Say
from slack_sdk import WebClient

from archer.agent import invoke_agent
from archer.agent.utils import markdown_to_slack
from archer.defaults import DEFAULT_LOADING_TEXT


def handle_message_events(
    message: dict,
    say: Say,
    logger: logging.Logger,
    context: BoltContext,
    client: WebClient,
):
    """
    Handle regular message events in DMs and channels.
    This is different from assistant events which are for Slack's AI assistant feature.
    """
    try:
        # Skip messages from bots to avoid loops
        if message.get("bot_id"):
            return

        # Skip messages in channels (only handle DMs for now)
        # Check if it's a DM by looking at the channel_id prefix
        if not context.channel_id.startswith("D"):
            return

        # Extract message details
        user_message = message.get("text", "")
        user_id = message.get("user")
        channel_id = context.channel_id
        message_ts = message.get("ts")

        # Generate a thread_id based on the channel and message timestamp
        thread_id = f"{channel_id}:{message_ts}"
        logger.info(f"Handling message event - thread_id: {thread_id}, user: {user_id}")

        # Get conversation history for context
        conversation_history = []
        try:
            # Get recent messages in the DM
            history = client.conversations_history(
                channel=channel_id,
                limit=10,
            )
            
            for msg in history.get("messages", []):
                # Skip the current message
                if msg.get("ts") == message_ts:
                    continue
                    
                # Determine role based on presence of bot_id
                role = "user" if msg.get("bot_id") is None else "assistant"
                conversation_history.append({"role": role, "content": msg.get("text", "")})
                
            # Reverse to get chronological order
            conversation_history.reverse()
            
        except Exception as e:
            logger.warning(f"Failed to get conversation history: {e}")

        # Invoke the agent with the user message and conversation history
        response = invoke_agent(
            user_id=user_id, 
            prompt=user_message, 
            context=conversation_history, 
            thread_id=thread_id
        )

        # Log the response for debugging
        logger.info(f"Agent response type: {type(response)}")
        logger.info(f"Agent response auth_message: {response.auth_message}")
        logger.info(f"Agent response thread_id: {response.thread_id}")
        logger.info(f"Agent response has content: {response.content is not None}")

        # Check if the agent needs authorization
        if response.auth_message:
            # Format the auth message for Slack
            auth_message = response.auth_message
            logger.info(f"Auth message detected: {auth_message}")

            # Add instructions for the user
            auth_message += "\n\nAfter authorizing, click the button below to continue:"

            # Send message with a button that will provide a trigger_id when clicked
            say({
                "text": auth_message,
                "blocks": [
                    {"type": "section", "text": {"type": "mrkdwn", "text": auth_message}},
                    {
                        "type": "actions",
                        "elements": [
                            {
                                "type": "button",
                                "text": {
                                    "type": "plain_text",
                                    "text": "Authorization Complete",
                                    "emoji": True,
                                },
                                "value": json.dumps({
                                    "user_id": user_id,
                                    "channel_id": channel_id,
                                    "thread_ts": message_ts,  # Use message_ts as thread_ts for regular messages
                                    "message": user_message,
                                    "thread_id": response.thread_id,
                                }),
                                "action_id": "auth_complete_button",
                            }
                        ],
                    },
                ],
            })

        else:
            # If no auth_message, just send the response content
            content = (
                markdown_to_slack(response.content) if hasattr(response, "content") else response
            )
            say(content)

    except Exception:
        logger.exception("Failed to handle a message event")
        say(":warning: Looks like I had some trouble processing your message. Please try again.")
