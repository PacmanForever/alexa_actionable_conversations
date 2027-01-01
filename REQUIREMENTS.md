# Project requirements

## Integration

- **Name:** Alexa Actionable Conversations
- **Domain:** `alexa_actionable_conversations`
- **Minimum Home Assistant version:** 2026.6.0
- **Distribution:** HACS custom integration
- **Purpose:** Configure a trigger -> Alexa yes/no question -> Home Assistant actions flow entirely through Home Assistant's UI.

## MVP behavior

- Allow multiple configured conversations while maintaining one shared active Alexa question state and queueing additional triggers.
- Use Home Assistant's trigger, condition, and action selectors in the setup and options flows.
- Start the existing Alexa Actionable Notifications skill through Alexa Media Player or Alexa Devices.
- Pass the question, conversation event ID, and unique request ID through the state expected by the skill.
- Run the configured yes/no actions when the matching `alexa_actionable_notification` event arrives.
- Run a shared action before the yes- or no-specific action for yes/no responses only.
- Run response actions before starting a selected continuation. If action execution reports a Home Assistant error, report it and still advance to the selected continuation.
- Allow a shared continuation to follow either a yes or no answer. A yes- or no-specific continuation overrides the shared continuation for that answer.
- Route no-response, cancellation, and timeout through the no-response continuation, not the shared yes/no continuation.
- Keep only one request active per conversation and queue subsequent triggers until the response or timeout.
- Evaluate optional trigger conditions before queueing a conversation. Do not start it unless all configured conditions pass.
- If no response arrives within one minute after Alexa launches the skill, notify the user and continue the queue.
- Do not require the user to create YAML, scripts, blueprints, or automations. The only required helper is the `input_text.alexa_actionable_notification` of the Alexa Actionable Notifications setup.

## Non-goals for the MVP

- Replacing or hosting the Alexa skill or its backend.
- Managing arbitrary multi-turn dialogues or free-form answers.
- Defining variables or branching beyond yes/no response actions.
- Guaranteeing queue persistence across Home Assistant restarts.

## Quality and compatibility

- Use Home Assistant's public trigger, selector, script, and config-entry APIs.
- Validate the trigger and action configuration before saving and again during setup.
- Include focused unit and component tests.
- Validate the package with HACS and Hassfest workflows.
- Translate the config flow into English, Catalan, and Spanish.

## Security and privacy

- Do not store Alexa account credentials or tokens.
- Only run the action selected in the UI for the matching conversation and request ID.
- Ignore stale, unrelated, or unsupported Alexa response events.
- Do not log question contents, response contents, or skill credentials.
