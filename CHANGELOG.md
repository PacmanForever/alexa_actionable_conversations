# Alexa Actionable Conversations changelog

## 0.11.1

- Give users one minute to respond after the Alexa skill launches.
- Clarify that the `input_text.alexa_actionable_notification` helper is required for both Alexa launch transports.

## 0.11.0

- **Breaking:** require the `input_text.alexa_actionable_notification` helper and write every question through `input_text.set_value`. Show a notification instead of launching Alexa when the helper is missing, unavailable, or rejects the question.
- Fix the response timeout never firing, which left later conversations queued until a restart.
- Start the one-minute no-response timeout after the Alexa skill launches.

## 0.10.2

- Show a rocket indicator for configured response actions in conversation titles and menus.

## 0.10.1

- Clarify conversation settings and linking labels, with consistent spacing around icons.

## 0.10.0

- Edit an individual conversation settings section without stepping through the other sections.

## 0.9.2

- Combine conversation details, Alexa target, delay, and question in the first setup step, with triggers and conditions in the next step.

## 0.9.1

- Improve spacing between conversation names and status indicators.

## 0.9.0

- Add a shared action for yes/no answers, running before the answer-specific action.
- Exclude no-response, cancellation, and timeout routes from the shared action.

## 0.8.7

- Sort Alexa and conversation selectors alphabetically, and shorten conversation destination labels.
- Add screenshots showing multiple configured conversations and their sorted destinations.

## 0.8.6

- Add an optional delay in seconds before sending a triggered question.

## 0.8.5

- Place the three conversation status indicators after the conversation name.

## 0.8.4

- Distinguish incoming and outgoing conversation links with fixed icon positions.
- Document the title indicators.

## 0.8.3

- Use compact icons for trigger and linked-conversation status in conversation titles.
- Refresh existing conversation titles when the integration loads or a conversation changes.

## 0.8.2

- Refresh conversation trigger and continuation status in titles when the integration loads or a conversation changes.

## 0.8.1

- Fix Hassfest validation for translated conversation status labels.

## 0.8.0

- Add a shared continuation for yes/no answers, with answer-specific destinations taking precedence.
- Keep no-response, cancellation, and timeout on the separate no-response continuation.
- Show trigger and continuation status in conversation titles.

## 0.7.0

- Add optional conditions to conversation triggers.
- Separate response actions from conversation continuations in the configuration flow.
- Expose only supported response routes and allow unused actions and continuations to remain empty.

## 0.6.0

- Link conversations from each response and allow linked conversations without their own trigger.
- Support yes/no, no-response, cancellation, and timeout routes with optional actions and continuations.
- Add configurable conversation-chain limits, defaulting to 10 questions with an enforced maximum of 20.

## 0.5.1

- Explain that the Alexa Devices launch word follows the device language and is separate from the invocation name and conversation question.

## 0.5.0

- Create only the selected Alexa group during setup. Add the other group separately through Add integration.
- Exclude Alexa Media Player speaker groups from conversation targets.
- Clarify which Alexa launch option is Home Assistant's native integration.
- Check that the selected Alexa integration is loaded and has an available target before setup.
- Configure the Alexa Devices launch command prefix to match the Alexa device language.

## 0.4.0

- Split conversations into Alexa Media Player and Alexa Devices groups, each with shared settings.
- Create both groups on initial setup and serialize questions across them.
- Previous beta configurations require a fresh setup.
- Remove the redundant Alexa launch integration field from individual conversation forms.
- Fix release-name workflow by checking out the repository before editing the release.

## 0.3.0

- Add independent conversation subentries and a shared queue for questions from all conversations.
- Migrate existing conversations and shared Alexa settings automatically.
- Separate optional global Alexa settings from conversation setup and translate duplicate-setup messages.

## 0.2.2

- Preserve existing conversation values throughout the multi-step edit flow.

## 0.2.1

- Move the Alexa Media Player skill ID to shared integration settings instead of the conversation setup flow.
- Show a clear error if Alexa Media Player is used before the shared skill ID is configured.

## 0.2.0

- Split conversation setup and editing into four focused steps.
- Add an option to disable and re-enable a conversation.
- Add shared Alexa Media Player skill ID settings.

## 0.1.1

- Fix yes/no response handling by correlating Alexa responses with the event ID provided by the skill.

## 0.1.0

- Add UI-configured Home Assistant triggers, Alexa yes/no questions, and response actions.
- Launch Alexa Actionable Notifications through Alexa Media Player or Alexa Devices.
- Queue simultaneous triggers and expire unanswered requests after three minutes.
- Add HACS metadata, translations, test workflows, and compatibility reporting.
