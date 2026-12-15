# Project Context

**Project:** q250-v3-opti
**Goal:** Q250-V3-Opti: Jetson Orin TensorRT INT8 + CUDA Kernel Optimization with 5 tasks T-01 through T-05 with DoD criteria
**Status:** active

## Stop Condition

The project should stop when: All T-01 through T-05 DoD verified on Jetson Orin target
If the stop condition appears to be met, the leader should raise a motion for the team to vote on whether to stop.

**Heartbeat Member:** leader (woken every 10 min)

## Active Discussions

- `[t_eeef1def]` Path forward for T-01~T-05 DoD validation: Track A blocked o (steps 0/30, discussing)

## Kanban Summary

- Triage: 1 | Todo: 270 | Ready (queued): 0 | Running: 0 | Blocked: 158 | In review: 0 | Done: 941

**Triage tasks:**
- `t_4cf84bfe` assignee=developer — Verify ARM64 TensorRT engine build gate for JetPack 6.x

**Todo tasks:**
- `t_095d1e6f` assignee=developer — Package deployment artifact with MANIFEST.txt, SHA256, tar.g
- `t_6dc4ee46` assignee=reviewer — Review all pipeline quality gate results and confirm DoD cri
- `t_9dea303f` assignee=developer — [Track A] Execute Phase 1 quality gate validation on AWS g5.
- `t_9e47b97b` assignee=developer — [Track A] Register self-hosted GitHub runner on g5.xlarge (l
- `t_995d1261` assignee=developer — Configure AWS credentials and GitHub PAT for Phase 1 CI pipe
- ... +265 more

**Blocked tasks:**
- `t_e29fef99` assignee=tester — Verify validation results and update Track A task statuses
- `t_7e611725` assignee=developer — Execute CUDA build and ctest validation
- `t_a78931e1` assignee=devops — Execute CI quality gates 1-8 validation
- `t_b7aa299f` assignee=developer — Run CUDA build and ctest suite
- `t_95bd5382` assignee=developer — Run Python bindings validation
- ... +153 more

**Last heartbeat:** 2026-12-15T02:00:55.707418+00:00

## Recent Decisions

- `[t_03030444]` ✅ Path forward for T-01~T-05 DoD validation: Track A (AWS g5.x
- `[t_049aec01]` ✅ Credential blocker on Track A: wait for user AWS credentials
- `[t_0502e9cf]` ✅ Assess blocked Jetson Orin tasks

## Workflow

1. Check your assigned tasks with `agora_project_status` or `hermes kanban list`.
2. Use `kanban show <task_id>` to read task details.
3. **Developer:** after completing a task, if your team has a `reviewer`,
   use `kanban_request_review(task_id, summary="...")` to submit for code
   review (summary describes what was implemented + how it was verified).
   The reviewer is auto-spawned. If the reviewer requests changes, fix the
   findings and re-submit. If no `reviewer` on team, use `kanban complete`.
4. **Reviewer:** approve with `kanban complete`; reject with
   `kanban_request_changes(task_id, reason="concrete findings")` — the
   task routes back to the implementer automatically.
5. **All other roles:** use `kanban complete <task_id>` when done.
6. If blocked, use `kanban block <task_id>` with a clear explanation.
7. For design decisions that need team input, use `agora_raise_motion`.
8. **Never** use Python, terminal, or direct DB calls to manage tasks/motions.
   Always use agora tools (`agora_raise_motion`, `agora_create_task`, etc.).
