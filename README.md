# Alexa Actionable Conversations

[![Version](https://img.shields.io/badge/dynamic/json?url=https%3A%2F%2Fraw.githubusercontent.com%2FPacmanForever%2Falexa_actionable_conversations%2Fmain%2Fcustom_components%2Falexa_actionable_conversations%2Fmanifest.json&query=%24.version&prefix=v&label=Version)](https://github.com/PacmanForever/alexa_actionable_conversations/releases)
[![Unit Tests](https://img.shields.io/github/actions/workflow/status/PacmanForever/alexa_actionable_conversations/tests.yml?branch=main&job=Unit%20tests&label=Unit%20Tests)](https://github.com/PacmanForever/alexa_actionable_conversations/actions/workflows/tests.yml)
[![Component Tests](https://img.shields.io/github/actions/workflow/status/PacmanForever/alexa_actionable_conversations/tests.yml?branch=main&job=Component%20tests&label=Component%20Tests)](https://github.com/PacmanForever/alexa_actionable_conversations/actions/workflows/tests.yml)
[![Marketplace Validation](https://img.shields.io/github/actions/workflow/status/PacmanForever/alexa_actionable_conversations/hacs.yml?branch=main&label=Marketplace%20Validation)](https://github.com/PacmanForever/alexa_actionable_conversations/actions/workflows/hacs.yml)
[![Hassfest Validation](https://img.shields.io/github/actions/workflow/status/PacmanForever/alexa_actionable_conversations/hassfest.yml?branch=main&label=Hassfest%20Validation)](https://github.com/PacmanForever/alexa_actionable_conversations/actions/workflows/hassfest.yml)
[![License](https://img.shields.io/github/license/PacmanForever/alexa_actionable_conversations?label=License)](LICENSE)
[![Coverage](https://img.shields.io/badge/coverage-%3E%3D95%25-brightgreen?label=Coverage)](https://github.com/PacmanForever/alexa_actionable_conversations/actions/workflows/tests.yml)
[![Home Assistant](https://img.shields.io/badge/dynamic/json?url=https%3A%2F%2Fraw.githubusercontent.com%2FPacmanForever%2Falexa_actionable_conversations%2Fmain%2Fdocs%2Fhome_assistant_compatibility.json&query=%24.tested_version&suffix=%20tested&label=Home%20Assistant&color=blue)](https://github.com/PacmanForever/alexa_actionable_conversations/actions/workflows/daily-ha.yml)
[![Daily Home Assistant Compatibility](https://img.shields.io/github/actions/workflow/status/PacmanForever/alexa_actionable_conversations/daily-ha.yml?branch=main&label=Daily%20Home%20Assistant%20Compatibility)](https://github.com/PacmanForever/alexa_actionable_conversations/actions/workflows/daily-ha.yml)

Create Home Assistant conversations in the UI using [Alexa Actionable Notifications](https://github.com/keatontaylor/alexa-actions). Choose a Home Assistant trigger, ask Alexa a question, configure actions for its response, and optionally link another conversation without creating scripts, blueprints, or automations.

## Requirements

- Home Assistant 2026.6.0 or newer.
- [Alexa Actionable Notifications](https://github.com/keatontaylor/alexa-actions) installed and fully configured, including its Alexa skill and backend. This integration will not work until that setup is complete.
- The `input_text.alexa_actionable_notification` helper from that setup, with a maximum length of 255 (see [below](#required-input_text-helper)).
- One supported Alexa launch method:
  - **[Alexa Media Player](https://github.com/alandtse/alexa_media_player) (Custom Integration)**: install and configure it, then select an individual Echo entity. Speaker groups are not selectable. The Alexa Actionable Notifications skill ID is configured once in the integration's shared Alexa settings.
  - **[Alexa Devices](https://www.home-assistant.io/integrations/alexa_devices/) (Native Integration)**: configure it, provide the shared skill invocation name, and select a device for each conversation. [Alexa Media Player](https://github.com/alandtse/alexa_media_player) is not required for this option.

This integration builds on Alexa Actionable Notifications; it does not replace the skill or backend. The backend must be able to reach Home Assistant and read the notification state through its API. Complete the upstream skill and backend setup before using this integration.

### [Alexa Devices](https://www.home-assistant.io/integrations/alexa_devices/) (Native Integration) or [Alexa Media Player](https://github.com/alandtse/alexa_media_player) (Custom Integration)

These are two alternative ways to tell an Alexa device to open the same Alexa Actionable Notifications skill. Choose the one you have set up in Home Assistant:

- **[Alexa Devices](https://www.home-assistant.io/integrations/alexa_devices/)** uses Home Assistant's built-in integration. Enter the shared skill invocation name, such as `actionable notifications`, and the launch word Alexa understands in the device's language, not Home Assistant's. For example, use `abre` for an Echo configured for Spanish or `open` for one configured for English. The integration sends `<launch word> <invocation name>` as a text command. The conversation's question is configured separately and is read after the skill opens. You do not need Alexa Media Player or a skill ID for this option.
- **[Alexa Media Player](https://github.com/alandtse/alexa_media_player)** uses the custom integration. Select an individual Echo entity, not a speaker group. Configure the Alexa Actionable Notifications skill ID once in the integration's general settings. You do not need [Alexa Devices](https://www.home-assistant.io/integrations/alexa_devices/) for this option.

Both options only launch the skill. The Alexa Actionable Notifications skill and backend handle the question and send its response back to Home Assistant, where this integration runs the configured actions and optional continuation.

### Required `input_text` helper

The integration writes each question to `input_text.alexa_actionable_notification`, where the Alexa Actionable Notifications backend reads it. You normally created this helper while [setting up the skill](https://github.com/keatontaylor/alexa-actions/blob/master/docs/home-assistant.md#install-the-helper-and-script). If you did not, add it to `configuration.yaml` and restart Home Assistant:

```yaml
input_text:
  alexa_actionable_notification:
    name: Alexa Actionable Notification Holder
    max: 255
```

You can also create it as a **Text** helper under **Settings > Devices & services > Helpers**. Its entity ID must be `input_text.alexa_actionable_notification`, and you must raise the maximum length to 255 because the default is 100.

This helper is required for both Alexa Devices and Alexa Media Player. The selected transport only changes how the skill is launched.

If the helper is missing, unavailable, or does not accept the question, Alexa is not launched and Home Assistant shows a notification.

You do **not** need to create the upstream `Activate Alexa Actionable Notification` script, a blueprint, or an automation to use this integration. The integration prepares the notification state itself, launches the skill using the selected Alexa transport, and routes the skill's `alexa_actionable_notification` response event to the configured yes/no actions. Each question has a unique event ID so its response is matched to the right conversation.

The upstream script is still useful if you want to launch Alexa Actionable Notifications yourself from a separate Home Assistant automation or script, outside this integration.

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

## Create conversations

1. Add **Alexa Actionable Conversations** from **Settings > Devices & services > Add integration**. Select **[Alexa Media Player](https://github.com/alandtse/alexa_media_player) (Custom Integration)** or **[Alexa Devices](https://www.home-assistant.io/integrations/alexa_devices/) (Native Integration)** and enter its shared setting. Only the selected group is created.
2. To add the other group, go to **Settings > Devices & services > Add integration** again, select **Alexa Actionable Conversations**, then choose the other Alexa method.
3. On the group page, choose **New conversation**. Name it and choose whether it is enabled.
4. Select an individual [Alexa Media Player](https://github.com/alandtse/alexa_media_player) Echo entity or an [Alexa Devices](https://www.home-assistant.io/integrations/alexa_devices/) device for this conversation. Alexa speaker groups are excluded because they may not launch the question correctly.
5. Choose one or more Home Assistant triggers using the visual trigger editor, optionally add conditions and a delay in seconds, and write the question. The conversation starts only when all conditions are true, then waits for the configured delay before sending the question. Leave the trigger empty for a conversation that is started only by another conversation.
6. Configure a shared action for yes/no answers, optional yes- and no-specific actions, and an action for no response in the response-actions step. The shared action runs first and does not run for cancellation, no response, or timeout. In the separate conversation-links step, optionally select a next conversation for each result.

Add more conversations from the integration page. Each can be edited, disabled, or deleted independently. Use each group's **Configure** button to change its shared skill ID or invocation name. A group can be deleted in Home Assistant, which also deletes its conversations. Add the integration again and select the missing method to recreate a deleted group.

### Screenshots

These are captures of the real Home Assistant interface, not mockups. The status icons in the multi-conversation image are illustrative overlays showing configured feature combinations; the sample conversations themselves have no triggers, response actions, or continuations, and were never launched. The original configuration screens were captured on Home Assistant 2026.12.2; the updated method picker and new multi-conversation screens were captured on 2026.10.4. The Alexa Media Player path uses a local synthetic Echo and a placeholder skill ID. No Alexa account, Alexa Actionable Notifications service, or physical device is connected.

**Choose an Alexa launch method**

![The setup dialog offering Alexa Media Player and native Alexa Devices launch methods.](docs/images/alexa-method.png)

**Multiple configured conversations**

![The integration page with four conversations and illustrative trigger, action, and link status icons.](docs/images/alexa-conversations-multiple.png)

**Configure shared Alexa settings**

![The shared skill ID field and the default maximum of 10 questions per linked chain.](docs/images/alexa-group-settings.png)

**Select the conversation's Echo**

![The conversation Alexa settings form with the synthetic demo Echo selected.](docs/images/alexa-demo-device.png)

**Set the trigger and question**

![The trigger and question form with an empty optional trigger and a sample question.](docs/images/alexa-trigger-question.png)

**Configure response actions**

![The separate Home Assistant action fields for yes, no, and no response.](docs/images/alexa-response-actions.png)

**Choose conversation links**

![The separate continuation selectors for yes/no answers and no response.](docs/images/alexa-conversation-links.png)

**Alphabetically sorted conversation destinations**

![The continuation selector listing End conversation and four conversations alphabetically without the integration-type suffix.](docs/images/alexa-conversation-options-sorted.png)

Conversation titles end with four fixed icon positions, in this order: `🔗` means another conversation links to this one, otherwise `▪️`; `⚡` means it has a trigger, otherwise `▪️`; `🚀` means it has response actions, otherwise `▪️`; and `🔗` means it links to a next conversation, otherwise `▪️`. For example, `Doorbell 🔗 ⚡ 🚀 🔗` has response actions, is triggered, is linked from another conversation, and continues to another conversation.

Configurations from version 0.3.0 and earlier are not migrated. Remove the old beta integration and add it again to set up the groups and conversations.

Alexa Actionable Notifications uses one shared question state. If triggers from any conversations fire while a question is waiting for an answer, the integration queues them and starts the next question after the current response or timeout. Editing, disabling, or deleting a conversation removes its queued questions without interrupting unrelated conversations. If its question has already launched, the integration waits for its response or timeout before starting the next one, and does not run its old response actions.

Questions are limited by the 255-character state expected by Alexa Actionable Notifications. A question that exceeds the limit is not launched and creates a Home Assistant notification. Questions may use Home Assistant templates and receive the trigger variables.

### Link conversations

Yes and no answers can use a shared action and a shared next conversation, regardless of which answer Alexa returns. The shared action runs before the yes- or no-specific action. A yes- or no-specific destination overrides the shared destination for that answer. No response, Alexa cancellation, and timeout do not run the shared action or use the shared destination; they use the separate no-response action and continuation. The response actions finish before the selected continuation starts. If action execution raises a Home Assistant error, it is logged and reported, but later response actions and the configured continuation still run.

The next-conversation selectors are separate from the action editors, so links do not require automations or scripts. A linked conversation does not need its own trigger; a trigger starts a new chain, while links preserve the current chain and its response variables. Conditions are evaluated when a Home Assistant trigger starts a conversation. A linked continuation does not re-run the target conversation's trigger or conditions.

The maximum number of questions in a linked chain is configurable in the group's shared Alexa settings. It defaults to 10 and is hard-capped at 20, including when a value is changed outside the UI. Reaching the limit stops that chain, sends a Home Assistant notification, and allows other queued questions to proceed. This guard covers links managed by this integration, not cycles created by external automations.

## Supported response types

The integration currently sends a text question, so only these response routes are configurable:

| Response type | Actions | Optional next conversation |
| --- | --- | --- |
| Yes | Yes | Yes |
| No | Yes | Yes |
| Choose from options | Not supported yet | Not supported yet |
| Number | Not supported yet | Not supported yet |
| Duration | Not supported yet | Not supported yet |
| Date or time | Not supported yet | Not supported yet |
| Free text | Not supported yet | Not supported yet |
| No response or cancellation | Yes | Yes |
| Timeout | Yes | Yes |

Yes and no use their own action fields. A no-response event, cancellation, or timeout uses its own action field and can also continue to another conversation. The unsupported response types are listed as future reference; they are not currently configurable.

## Tests

The project has separate unit and component test jobs, combined coverage reporting, HACS and Hassfest validation, and a daily compatibility check against the latest Home Assistant release.

Run the test suite locally with:

```sh
python -m pytest -q
```

See [requirements](REQUIREMENTS.md), the [changelog](CHANGELOG.md), and the [Home Assistant HACS integration guide](docs/HA_HACS_Integration_Creation_Guide.md).
