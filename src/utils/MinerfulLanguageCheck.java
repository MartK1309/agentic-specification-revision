import dk.brics.automaton.Automaton;
import dk.brics.automaton.RegExp;
import java.io.BufferedReader;
import java.io.InputStreamReader;
import java.io.PrintStream;
import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.List;
import java.util.Map;

/** Compares the finite activity sequences accepted by two DECLARE specifications. */
public class MinerfulLanguageCheck {
    static final String NONE = "NONE";
    static final String[] VARIANTS = {"full", "nonempty"};
    static final Map<String, Automaton> languageCache = new HashMap<>();

    /** Keep exactly the cases over this alphabet that satisfy every constraint in the specification. */
    static Automaton language(String alphabet, List<String> expressions, boolean nonempty) {
        String key = alphabet + "\n" + String.join("\n", expressions) + "\n" + nonempty;
        Automaton cached = languageCache.get(key);
        if (cached != null) return cached;
        Automaton result = new RegExp("[" + alphabet + "]*").toAutomaton();
        for (String expression : expressions) {
            result = result.intersection(new RegExp(expression).toAutomaton());
            result.minimize();
        }
        if (nonempty) result = result.minus(Automaton.makeEmptyString());
        languageCache.put(key, result);
        return result;
    }

    static String show(String text) {
        return text == null ? NONE : text;
    }

    /** Check inclusion in both directions and report a shortest counterexample for each failed check. */
    static void compareAcceptedCases(String id, String alphabet, List<String> currentSpecificationExpressions,
            List<String> referenceSpecificationExpressions, PrintStream output) {
        for (int variant = 0; variant < VARIANTS.length; variant++) {
            boolean nonempty = variant == 1;
            Automaton currentLanguage = language(alphabet, currentSpecificationExpressions, nonempty);
            Automaton referenceLanguage = language(alphabet, referenceSpecificationExpressions, nonempty);
            boolean isSound = currentLanguage.subsetOf(referenceLanguage);
            boolean isComplete = referenceLanguage.subsetOf(currentLanguage);
            String unsound = currentLanguage.minus(referenceLanguage).getShortestExample(true);
            String incomplete = referenceLanguage.minus(currentLanguage).getShortestExample(true);
            output.println(String.join("\t", id, VARIANTS[variant], String.valueOf(isSound),
                    String.valueOf(isComplete), String.valueOf(!currentLanguage.isEmpty()),
                    show(unsound), show(incomplete)));
        }
    }

    /** Read comparisons from Python. Each END completes one pair of specifications. */
    public static void main(String[] arguments) throws Exception {
        BufferedReader reader = new BufferedReader(new InputStreamReader(System.in, StandardCharsets.UTF_8));
        PrintStream output = new PrintStream(System.out, false, "UTF-8");
        String id = "";
        String alphabet = "";
        List<String> currentSpecificationExpressions = new ArrayList<>();
        List<String> referenceSpecificationExpressions = new ArrayList<>();
        String line;
        while ((line = reader.readLine()) != null) {
            String[] parts = line.split("\t", -1);
            switch (parts[0]) {
                case "JOB" -> {
                    id = parts[1];
                    currentSpecificationExpressions.clear();
                    referenceSpecificationExpressions.clear();
                }
                case "ALPHABET" -> alphabet = parts[1];
                case "MODEL" -> currentSpecificationExpressions.add(parts[1]);
                case "GOLD" -> referenceSpecificationExpressions.add(parts[1]);
                case "END" -> compareAcceptedCases(id, alphabet, currentSpecificationExpressions,
                        referenceSpecificationExpressions, output);
                default -> throw new IllegalArgumentException(line);
            }
        }
        output.flush();
    }
}
