
# Idea

- save results automatically from a number of execs, or checks

# Idea Usage

- as class and as a function
- Planned as a wrapper similar to function calls and log events with context
- mainly tracks Exec-Results/Checks from Exec or a helper function
- Devdide in steps and branching -> Multi Exec Result
- additionally defined a s

```python
@record_result
def test(recursion:bool=False):
    
    Results.with_exec():
        test_func() # The output of the function is recorded
    
    Results.record_checks():
        Checks.run_checks()
    
    if not recursion:
        _test(True) # Another function with results -> marked as sub_result
# -> test returns two values, the result dataclass and whatever the function is returning
```

# External idea
- Connect a general event id so that any func call or result can attach to one event -> Extra Context