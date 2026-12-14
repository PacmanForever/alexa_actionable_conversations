# Alexa Actionable Conversations

<p align="center"><img src="logo.png" alt="Alexa Actionable Conversations logo" width="220"></p>

[![Version](https://img.shields.io/badge/dynamic/json?url=https%3A%2F%2Fraw.githubusercontent.com%2FPacmanForever%2Falexa_actionable_conversations%2Fmain%2Fcustom_components%2Falexa_actionable_conversations%2Fmanifest.json&query=%24.version&prefix=v&label=Version)](https://github.com/PacmanForever/alexa_actionable_conversations/releases)
[![Unit Tests](https://img.shields.io/github/actions/workflow/status/PacmanForever/alexa_actionable_conversations/tests.yml?branch=main&job=Unit%20tests&label=Unit%20Tests)](https://github.com/PacmanForever/alexa_actionable_conversations/actions/workflows/tests.yml)
[![Component Tests](https://img.shields.io/github/actions/workflow/status/PacmanForever/alexa_actionable_conversations/tests.yml?branch=main&job=Component%20tests&label=Component%20Tests)](https://github.com/PacmanForever/alexa_actionable_conversations/actions/workflows/tests.yml)
[![Marketplace Validation](https://img.shields.io/github/actions/workflow/status/PacmanForever/alexa_actionable_conversations/hacs.yml?branch=main&label=Marketplace%20Validation)](https://github.com/PacmanForever/alexa_actionable_conversations/actions/workflows/hacs.yml)
[![Hassfest Validation](https://img.shields.io/github/actions/workflow/status/PacmanForever/alexa_actionable_conversations/hassfest.yml?branch=main&label=Hassfest%20Validation)](https://github.com/PacmanForever/alexa_actionable_conversations/actions/workflows/hassfest.yml)
[![License](https://img.shields.io/github/license/PacmanForever/alexa_actionable_conversations?label=License)](LICENSE)
[![Coverage](https://img.shields.io/badge/coverage-%3E%3D95%25-brightgreen?label=Coverage)](https://github.com/PacmanForever/alexa_actionable_conversations/actions/workflows/tests.yml)
[![Home Assistant](https://img.shields.io/badge/dynamic/json?url=https%3A%2F%2Fraw.githubusercontent.com%2FPacmanForever%2Falexa_actionable_conversations%2Fmain%2Fdocs%2Fhome_assistant_compatibility.json&query=%24.tested_version&suffix=%20tested&label=Home%20Assistant&color=blue)](https://github.com/PacmanForever/alexa_actionable_conversations/actions/workflows/daily-ha.yml)
[![Daily Home Assistant Compatibility](https://img.shields.io/github/actions/workflow/status/PacmanForever/alexa_actionable_conversations/daily-ha.yml?branch=main&label=Daily%20Home%20Assistant%20Compatibility)](https://github.com/PacmanForever/alexa_actionable_conversations/actions/workflows/daily-ha.yml)

Create Home Assistant conversations in the UI using [Alexa Actionable Notifications](https://github.com/keatontaylor/alexa-actions). Choose a Home Assistant trigger, ask Alexa a yes/no question, and configure the actions for either answer without creating scripts, blueprints, or automations.

## Requirements

- Home Assistant 2026.6.0 or newer.
- [Alexa Actionable Notifications](https://github.com/keatontaylor/alexa-actions) installed and fully configured, including its Alexa skill and backend. This integration will not work until that setup is complete.
- One supported Alexa launch method:
  - **Alexa Media Player**: select an Alexa Media Player entity and provide the skill ID.
  - **Alexa Devices**: select an Alexa device and provide the skill invocation name.

This integration builds on Alexa Actionable Notifications; it does not replace the skill or backend. It prepares the state expected by the skill, launches it, and routes the skill's `alexa_actionable_notification` response event to the configured yes/no actions. Each question uses a unique event ID to match the skill's standard response format. No YAML, helper, script, blueprint, or automation is required in Home Assistant.

## Acknowledgements

Requires the Alexa skill and backend fully configured: [https://github.com/keatontaylor/alexa-actions](https://github.com/keatontaylor/alexa-actions). Thanks to its maintainers and contributors.

## Installation

### Marketplace (formerly HACS)

1. In Home Assistant 2026.11 or newer, open **Settings** > **Marketplace**.
2. Search for **Alexa Actionable Conversations** and select **Install**.
3. If the integration is not listed, add this repository as a custom integration repository in HACS.
4. Restart Home Assistant, then go to **Settings** > **Devices & services** > **Add integration** and search for **Alexa Actionable Conversations**.

On Home Assistant 2026.10 or older, search for the integration in HACS.

### Manual

Copy `custom_components/alexa_actionable_conversations` into the `custom_components` directory of your Home Assistant configuration, then restart Home Assistant.

## Create a conversation

1. Add **Alexa Actionable Conversations** from **Settings > Devices & services > Add integration**.
2. Give the conversation a name and choose a trigger using Home Assistant's visual trigger editor.
3. Write the question and choose the Alexa launch integration and device.
4. Configure the yes and optional no actions in the visual action editors.
5. Save. The conversation starts when its trigger fires. Edit or remove it from the integration's options.

The Alexa Media Player skill ID is shared integration configuration. Set it during initial setup, then update it later under **Options > Alexa general settings**.

The MVP supports one configured conversation because Alexa Actionable Notifications uses a single shared question state. If several triggers fire while a question is waiting for an answer, the integration queues them and starts the next question after the current response or timeout.

Questions are limited by the 255-character state expected by Alexa Actionable Notifications. A question that exceeds the limit is not launched and creates a Home Assistant notification. Questions may use Home Assistant templates and receive the trigger variables.

## Tests

The project has separate unit and component test jobs, combined coverage reporting, HACS and Hassfest validation, and a daily compatibility check against the latest Home Assistant release.

Run the test suite locally with:

```sh
python -m pytest -q
```

See [requirements](REQUIREMENTS.md), the [changelog](CHANGELOG.md), and the [Home Assistant HACS integration guide](docs/HA_HACS_Integration_Creation_Guide.md).
