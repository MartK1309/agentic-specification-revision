import dk.brics.automaton.Automaton;
import dk.brics.automaton.RegExp;
import dk.brics.automaton.State;
import java.io.BufferedReader;
import java.io.InputStreamReader;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.List;
import java.util.Map;

/** Reads lines "id TAB alphabet TAB expression [TAB expression ...]" and prints, per line, the
 *  minimal complete deterministic automaton of the expressions' intersection over the alphabet:
 *  "A id stateCount initial acceptingList" then "T id from character to" lines. State dead marks a missing step. */
public class RegexDiagram {
    public static void main(String[] arguments) throws Exception {
        BufferedReader reader = new BufferedReader(new InputStreamReader(System.in, "UTF-8"));
        String line;
        while ((line = reader.readLine()) != null) {
            if (line.isBlank()) continue;
            String[] parts = line.split("\t", -1);
            String id = parts[0], alphabet = parts[1];
            Automaton automaton = new RegExp("[" + alphabet + "]*").toAutomaton();
            for (int index = 2; index < parts.length; index++) {
                automaton = automaton.intersection(new RegExp(parts[index]).toAutomaton());
            }
            automaton.minimize();
            Map<State, Integer> numbers = new HashMap<>();
            List<State> order = new ArrayList<>();
            List<State> queue = new ArrayList<>();
            queue.add(automaton.getInitialState());
            numbers.put(automaton.getInitialState(), 0);
            order.add(automaton.getInitialState());
            for (int index = 0; index < queue.size(); index++) {
                State state = queue.get(index);
                for (char character : alphabet.toCharArray()) {
                    State next = state.step(character);
                    if (next != null && !numbers.containsKey(next)) {
                        numbers.put(next, order.size());
                        order.add(next);
                        queue.add(next);
                    }
                }
            }
            StringBuilder accepting = new StringBuilder();
            for (State state : order) if (state.isAccept()) accepting.append(accepting.length() > 0 ? "," : "").append(numbers.get(state));
            System.out.println("A\t" + id + "\t" + order.size() + "\t0\t" + accepting);
            for (State state : order) {
                for (char character : alphabet.toCharArray()) {
                    State next = state.step(character);
                    System.out.println("T\t" + id + "\t" + numbers.get(state) + "\t" + character + "\t" + (next == null ? "dead" : numbers.get(next)));
                }
            }
        }
        System.out.flush();
    }
}
