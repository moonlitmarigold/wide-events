# Changelog

All notable changes to this project are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and the project uses
[Semantic Versioning](https://semver.org/).

## [0.1.0] - unreleased

The first release.

### Added

- `@log_event`: one wide event per call, logged as one JSON line when the function returns or raises. Nested calls
  merge into the outer event under the function's name.
- `LogEvent` and event blocks: write fields into the current event from anywhere, grouped under a namespace,
  nested under a parent, with timers through `TimerEventBlock`.
- Collectors for `log_event`: exception, timing, timestamps, outcome, identity and result type.
- `record_function_call`, `record_function_call_in_event` and `log_event_with_call`: record the arguments (secrets
  redacted), environment and resources of single calls, on their own logger or inside the running event.
- `Settings`, the composition root: the collectors that run and their order, the logging config, and the debug
  switches `debug` and `debug_events`.
- `DEFAULT_LOGGING`, a `logging.config.dictConfig` dict: events to `logs/wide_events.log`, warnings and errors to a
  rich console.
- Triggers: namespaced functions started by name, with `@require_args`, conditions, `ExceptionTrigger`,
  `try_first` / `try_last`, factories for triggers with state, and an explicit order per namespace. The collectors
  run on them.
- Results and checks (experimental): `InlineCheck`, `Checks`, `record_result` and `ResultRecorder` count the
  outcome of steps, calls and checks into a `MultiResult`.
- The `ui` extra: a live `ProgressDisplay` and arrow-key `Menu`s that share the console with the log output.
- Context classes (`ContextDict`, `ContextList`, `SingleValueContext`, `ContextCollection`) for values that code
  writes to from anywhere during a unit of work.

[0.1.0]: https://github.com/moonlitmarigold/wide-events/releases/tag/v0.1.0
