Logical negations of Declare templates
======================================

`regular_expressions.json` is based on [MINERful's negative expression file](https://github.com/Process-in-Chains/MINERful/blob/a5c5054e91c77d6b6525a63faa7ee3e7576067c8/re-ltlf-fsa/MINERful-negative-constraints--regular-expressions.json) at commit `a5c5054`. MINERful uses its file to generate logs that violate chosen constraints (`MinerFulLogMaker`). This file instead gives one exact logical negation per constraint template, which `src/utils/regex_diagrams.py` uses to build counterexamples.

For each template, the negative expression in `regular_expressions.json` should accept exactly the traces that violate the constraint. These are the traces that the corresponding positive expression in MINERful's `MINERful-discoverable-constraints--regular-expressions.json` rejects. For 18 templates the old negative expression rejected traces that violate the constraint, accepted traces that satisfy it, or both. This file replaces those 18 expressions and adds Choice and ExclusiveChoice, which MINERful's file does not list. In each section below, "Old" is MINERful's expression and "New" is the expression in this file.

Each new expression was compared with the complement of the positive expression of the same template, using dk.brics (`third_party/minerful/lib/automaton.jar`) over the alphabets {a, b, x} and {a, b, c, x}. The comparison covers traces of every length, including the empty trace. All 30 templates in this file are exact. The argument order of each key is kept as printed, so `Precedence(b, a)` means "every a has a b before it".

## Response(a, b)
Every a is followed later by a b.
- Old `[^a]*([a][^b]*){1,}[^ab]*` accepts a trace only when no b follows the first a.
- New `.*[a][^b]*` accepts a trace when no b follows the last a.
- The trace `a, b, a` violates `Response(a, b)` because the final `a` has no later `b`. Its logical negation should accept this trace because, by definition, it accepts exactly the traces that violate the constraint. The old negative expression incorrectly rejects the trace because a `b` follows the first `a`. The new negative expression correctly accepts the trace because no `b` follows the final `a`.

With `Init(a)` and `AtLeast1(b)`, the old negative expression leaves no trace at all. The first event must be `a`, a `b` must occur, and the old expression allows no `b` after the first `a`. The new negative expression allows `a, b, a`.

## Precedence(b, a)
Every a has a b somewhere before it.
- Old `([^b]*[a]){1,}[^a]*` accepts a trace only when a occurs and no b comes before the last a.
- New `[^b]*[a].*` accepts a trace when no b comes before the first a.
- The trace `a, b, a` violates `Precedence(b, a)` because the first `a` occurs before any `b`. The old negative expression incorrectly rejects the trace because it requires all occurrences of `a` to come before any `b`, and the final `a` comes after a `b`. The new negative expression correctly accepts the trace because the first `a` already violates the constraint, regardless of what follows.

## AlternateResponse(a, b)
Every a is followed by a b before the next a.
- Old `[^a]*(([a][^b]*)|([a][^b]*[a][^b]*[b][^a]*)){1,}`.
- New `.*[a][^b]*([a].*)?` accepts a trace when some a is followed by another a, or by the end of the trace, with no b in between.
- The trace `a, b, a` violates `AlternateResponse(a, b)` because the trace ends before the final `a` gets a `b`. The old negative expression incorrectly rejects the trace because it cannot get past the first `a, b` pair. The new negative expression correctly accepts the trace because it can skip that pair and identify the final `a` with no later `b`.

## AlternatePrecedence(b, a)
Every a has a b before it, after the previous a.
- Old `(([^b]*[a]){1,}[^a]*)|([^a]*[b][^a]*[a][^b]*[a][^a]*){1,}` accepts a trace only when no b comes before the last a, or when a b comes before the first a.
- New `[^b]*[a].*|.*[a][^b]*[a].*` accepts a trace when the first a has no b before it, or when two a's have no b between them.
- The trace `a, b, a` violates `AlternatePrecedence(b, a)` because the first `a` occurs before any `b`. The old negative expression incorrectly rejects the trace: its first alternative cannot read the final `a` after the `b`, and its second alternative requires a `b` before the first `a`. The new negative expression correctly accepts the trace as soon as it finds the first `a` without an earlier `b`, regardless of what follows.

## ChainResponse(a, b)
Every a is directly followed by b.
- Old `[^a]*(([a][^b]*)|([a][^b][^a]*)){1,}` accepts a trace only when the first a is not directly followed by b.
- New `.*[a]([^b].*)?` accepts a trace when some a is directly followed by something other than b, or ends the trace.
- The trace `a, b, a` violates `ChainResponse(a, b)` because there is no event immediately after the final `a`. The old negative expression incorrectly rejects the trace because it cannot get past the first `a, b` pair. The new negative expression correctly accepts the trace because it can skip that pair and identify the `a` at the end of the trace.

## ChainPrecedence(b, a)
Every a is directly preceded by b.
- Old `(([^b]*[a]){1,}[^a]*)|([^b][a][^a]*){1,}` accepts no trace that starts with b.
- New `([a]|.*[^b][a]).*` accepts a trace when some a starts the trace or is directly preceded by something other than b.
- The trace `b, a, a` violates `ChainPrecedence(b, a)` because the final `a` is immediately preceded by `a`, not `b`. The old negative expression incorrectly rejects the trace because neither alternative can start with `b`. The new negative expression correctly accepts the trace because it can skip the initial `b` and identify the two adjacent occurrences of `a`.

## NotResponse(a, b)
No a is followed later by a b.
- Old `[^a]*([a][^b]*[b][^ab]*){1,}[^ab]*` accepts a trace only when every a is followed later by a b.
- New `.*[a].*[b].*`.
- The trace `a, b, a` violates `NotResponse(a, b)` because a `b` follows the first `a`. The old negative expression incorrectly rejects the trace because it also requires a `b` after the final `a`. The new negative expression correctly accepts the trace because one `a` with a later `b` is enough to violate the constraint.

## NotPrecedence(b, a)
No a has a b before it.
- Old `[^a]*([b][^a]*[a][^a]*){1,}[^a]*` accepts exactly the traces where a occurs and every a has a b between it and the previous a (or the start).
- New `.*[b].*[a].*`.
- The trace `b, a, a` violates `NotPrecedence(b, a)` because the first `a` has an earlier `b`. The old negative expression incorrectly rejects the trace because it requires another `b` between the two occurrences of `a`. The new negative expression correctly accepts the trace because the initial `b, a` already violates the constraint.

## NotChainResponse(a, b)
No a is directly followed by b.
- Old `[^a]*([a][b][^a]*){1,}[^ab]*` accepts exactly the traces where a occurs and every a is directly followed by b.
- New `.*[a][b].*`.
- The trace `a, a, b` violates `NotChainResponse(a, b)` because the second `a` is immediately followed by `b`. The old negative expression incorrectly rejects the trace because the first `a` is followed by `a` instead. The new negative expression correctly accepts the trace because it can skip the first `a` and identify the forbidden `a, b` pair.

## NotChainPrecedence(b, a)
No a is directly preceded by b.
- Old `[^a]*([b][a][^a]*){1,}[^ab]*` accepts exactly the traces where a occurs and every a is directly preceded by b.
- New `.*[b][a].*`.
- The trace `b, a, a` violates `NotChainPrecedence(b, a)` because the first `a` is immediately preceded by `b`. The old negative expression incorrectly rejects the trace because the second `a` is preceded by `a` instead. The new negative expression correctly accepts the trace because the initial `b, a` pair already violates the constraint.

## Succession(a, b)
Every a is followed later by a b, and every b has an a before it.
- Old `([^a]*([a][^b]*){1,}[^ab]*)|(([^a]*[b]){1,}[^b]*)` accepts exactly the traces accepted by the old Response negative, plus the traces where b occurs and no a comes before the last b.
- New `.*[a][^b]*|[^a]*[b].*` accepts a trace when no b follows the last a, or when no a comes before the first b.
- The trace `a, b, a` violates `Succession(a, b)` because the final `a` has no later `b`. The old negative expression incorrectly rejects the trace because the first `a` does have a later `b`, and the only `b` has an earlier `a`. The new negative expression correctly accepts the trace because the unanswered final `a` alone violates the response part of the constraint.

## AlternateSuccession(a, b)
a and b alternate, starting with a and ending with b.
- Old `([^a]*(([a][^b]*)|([a][^b]*[a][^b]*[b][^a]*)){1,})|((([^a]*[b]){1,}[^b]*)|([^b]*[a][^b]*[b][^a]*[b][^b]*){1,})` is the old AlternateResponse negative plus a second part.
- New `.*[a][^b]*([a].*)?|[^a]*[b].*|.*[b][^a]*[b].*` accepts a trace when the trace violates the AlternateResponse part, when the first b has no a before it, or when two b's have no a between them.
- The trace `a, b, a` violates `AlternateSuccession(a, b)` because the final `a` has no later `b`. The old negative expression incorrectly rejects the trace because its response alternative cannot get past the first `a, b` pair, and neither of its other alternatives accepts that pair followed by a final `a`. The new negative expression correctly accepts the trace because it can skip the completed pair and identify the unanswered final `a`.

## ChainSuccession(a, b)
Every a is directly followed by b, and every b is directly preceded by a.
- Old `([^a]*(([a][^b]*)|([a][^b][^a]*)){1,})|((([^a]*[b]){1,}[^b]*)|([^a][b][^b]*){1,})` is the old ChainResponse negative plus a second part.
- New `.*[a]([^b].*)?|([b]|.*[^a][b]).*`.
- The trace `a, b, a` violates `ChainSuccession(a, b)` because no `b` immediately follows the final `a`. The old negative expression incorrectly rejects the trace because its response alternative cannot get past the valid `a, b` pair, and neither of its other alternatives accepts this trace. The new negative expression correctly accepts the trace because the final `a` alone violates the chain response part of the constraint.

## NotSuccession(a, b)
The printed positive `[^b]*([b][^a]*)*[^ba]*` and the LTLf formula `G((b -> X(G(!a))) & (a -> Z(H(!b))))` both say that no a comes after a b.
- Old `([^a]*([a][^b]*[b][^ab]*){1,}[^ab]*)|([^b]*([a][^b]*[b][^b]*){1,}[^b]*)` accepts only traces with an a before a b, so it is written for the reverse order.
- New `.*[b].*[a].*` follows the printed positive.
- The trace `b, a` violates the printed `NotSuccession(a, b)` constraint because an `a` follows a `b`. The trace `a, b` satisfies it. The old negative expression incorrectly rejects `b, a` and accepts `a, b` because it looks for the activities in the reverse order. The new negative expression correctly accepts `b, a` and rejects `a, b` because it requires a `b` with a later `a`.

The miner scores the other direction. On a log in which every trace is `a, b`, MINERful gives NotSuccession(a, b) an event-based confidence of 0 and NotSuccession(b, a) a confidence of 1, so a mined NotSuccession(a, b) means that no b comes after an a. The class agrees with the miner, because `getPossibleForwardConstraint()` returns `NotResponse(base, implied)`. The printed positive and LTLf formula were reversed in commit 46891ca ("Revising regular expressions"), which keeps the earlier positive `[^%1$s]*([%1$s][^%2$s]*)*[^%1$s%2$s]*` in a comment. This file keeps the printed order, so the arguments of this key have to be swapped before it is matched against a mined NotSuccession. If the earlier order is restored, the negative becomes `.*[a].*[b].*`.

## NotChainSuccession(a, b)
The printed positive `[^b]*([b][b]*[^ba][^b]*)*([^b]*|[b]*)` says that no b is directly followed by a.
- Old `([^a]*([a][b][^a]*){1,}[^ab]*)|([^b]*([a][b][^b]*){1,}[^ba]*)` accepts only traces that contain a directly followed by b, so it is written for the reverse order.
- New `.*[b][a].*` follows the printed positive.
- The trace `b, a` violates the printed `NotChainSuccession(a, b)` constraint because `b` is immediately followed by `a`. The trace `a, b` satisfies it. The old negative expression incorrectly rejects `b, a` and accepts `a, b` because it looks for the reverse pair. The new negative expression correctly accepts `b, a` and rejects `a, b` because it requires an adjacent `b, a` pair.

The miner again scores the other direction. On a log in which every trace is `a, b`, NotChainSuccession(a, b) gets an event-based confidence of 0 and NotChainSuccession(b, a) gets 1. `getPossibleForwardConstraint()` returns `NotChainResponse(base, implied)`, and the positive was reversed in the same commit 46891ca. If the earlier order is restored, the negative becomes `.*[a][b].*`.

## RespondedExistence(a, b)
If a occurs, b occurs too.
- Old `[^ab]*(([a][^b]*)|([b][^a]*))?` is the positive of NotCoExistence(a, b), so it accepts every trace in which a and b do not both occur, including traces without a.
- New `[^b]*[a][^b]*` accepts a trace when a occurs and b does not.
- The trace `b` satisfies `RespondedExistence(a, b)` because no `a` occurs, so the constraint imposes no requirement. The old negative expression incorrectly accepts the trace because `a` and `b` do not both occur. The new negative expression correctly rejects the trace because a violation requires an `a` to occur and `b` to be absent.

## Init(a) and End(a)
The first (or last) event is a.
- Old `[^a].*` and `.*[^a]` need at least one event.
- New `([^a].*)?` and `(.*[^a])?`.
- The empty trace violates both `Init(a)` and `End(a)` because it has neither a first nor a last event. The old negative expressions incorrectly reject the empty trace because each requires a non-`a` event. The new negative expressions correctly accept it because their groups are optional and can therefore cover zero events.

## Choice(a, b)
At least one of a and b occurs. MINERful's file does not list Choice. The negation `[^ab]*` is taken unchanged from `Choice.java`, where it was already exact.

## ExclusiveChoice(a, b)
At least one of a and b occurs, but not both.
- MINERful's positive template is `([^b]*[a][^b]*) | ([^a]*[b][^a]*)`. dk.brics reads the spaces around `|` as characters, so over {a, b, x} it accepts no trace at all. The negation here complements the positive without those spaces.
- Old negative `([^b]*[a][^b]*)|([^a]*[b][^a]*)` is the positive without spaces, so it accepts exactly the traces that satisfy the constraint.
- New `[^ab]*|.*[a].*[b].*|.*[b].*[a].*` accepts a trace when neither occurs or both occur.
- The trace `a` satisfies `ExclusiveChoice(a, b)` because only `a` occurs, while `a, b` violates it because both activities occur. The old negative expression incorrectly accepts `a` and rejects `a, b` because it tests for satisfaction rather than violation. The new negative expression correctly rejects `a` and accepts `a, b` because it requires either both activities or neither.
