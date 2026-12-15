"""Constants for Alexa Actionable Conversations."""

DOMAIN = "alexa_actionable_conversations"
SUBENTRY_TYPE_CONVERSATION = "conversation"

CONF_NAME = "name"
CONF_ENABLED = "enabled"
CONF_TRIGGERS = "triggers"
CONF_QUESTION = "question"
CONF_TRANSPORT = "transport"
CONF_ALEXA_ENTITY_ID = "alexa_entity_id"
CONF_DEVICE_ID = "device_id"
CONF_SKILL_ID = "skill_id"
CONF_INVOCATION_NAME = "invocation_name"
CONF_INVOCATION_PREFIX = "invocation_prefix"
DEFAULT_INVOCATION_PREFIX = "open"
CONF_YES_ACTIONS = "yes_actions"
CONF_NO_ACTIONS = "no_actions"
CONF_RESPONSE_ACTIONS = "response_actions"
CONF_NONE_ACTIONS = "none_actions"
CONF_YES_NEXT = "yes_next"
CONF_NO_NEXT = "no_next"
CONF_SELECT_NEXT = "select_next"
CONF_NUMERIC_NEXT = "numeric_next"
CONF_DURATION_NEXT = "duration_next"
CONF_DATE_TIME_NEXT = "date_time_next"
CONF_STRING_NEXT = "string_next"
CONF_NONE_NEXT = "none_next"
CONF_CHAIN_LIMIT = "chain_limit"

TRANSPORT_ALEXA_MEDIA = "alexa_media"
TRANSPORT_ALEXA_DEVICES = "alexa_devices"

INPUT_TEXT_ENTITY = "input_text.alexa_actionable_notification"
EVENT_RESPONSE = "alexa_actionable_notification"
RESPONSE_YES = "ResponseYes"
RESPONSE_NO = "ResponseNo"
RESPONSE_NONE = "ResponseNone"
RESPONSE_SELECT = "ResponseSelect"
RESPONSE_NUMERIC = "ResponseNumeric"
RESPONSE_DURATION = "ResponseDuration"
RESPONSE_STRING = "ResponseString"
RESPONSE_DATE_TIME = "ResponseDateTime"
RESPONSE_TIMEOUT = "ResponseTimeout"

MAX_STATE_LENGTH = 255
RESPONSE_TIMEOUT_SECONDS = 180
DEFAULT_CHAIN_LIMIT = 10
MAX_CHAIN_LIMIT = 20
