import warnings
import pm4py
from Declare4Py.D4PyEventLog import EventLog

def load_log(path: str) -> EventLog:
    """Load a XES event log and return a pm4py EventLog object."""
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        event_dataframe = pm4py.read_xes(path)
        log = pm4py.convert_to_event_log(event_dataframe)

    events = 0
    activities: set[str] = set()
    for trace in log:
        events += len(trace)
        activities.update(event["concept:name"] for event in trace)

    print(f"Cases: {len(log)}")
    print(f"Events: {events}")
    print(f"Activities ({len(activities)}): {sorted(activities)}")
    return log
