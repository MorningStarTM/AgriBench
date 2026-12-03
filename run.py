"""
Owns: the entry point.

  python run.py server                  real time server
  python run.py admin                   pygame admin window, connects to the server
  python run.py watch 7                 server plus window in one process, seed 7
  python run.py headless 7 3            virtual clock, no window, seed 7, 3 years
  python run.py replay runs/run_7.jsonl replay a saved run in the admin window

The same seed, the same actions and the same loan decisions must give
identical results in every mode.
"""
