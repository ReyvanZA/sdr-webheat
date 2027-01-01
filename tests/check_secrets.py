"""No keys, home addresses or private network addresses in the files or in their history."""
import re
import subprocess
import sys

BAD = re.compile(r'(gh[pousr]_\w{20}|github_pat_\w{20}|AKIA[0-9A-Z]{16}|-----BEGIN [A-Z ]*PRIVATE KEY|xox[bap]-\w{10}'
                 r'|\b192\.168\.\d+\.\d+|\b10\.\d+\.\d+\.\d+\b|(?i:password|secret|token)\s*[=:]\s*[\'"][^\'"]{6,})')
new = subprocess.run(['git', 'ls-files', '-co', '--exclude-standard', '-z'], capture_output=True, text=True, check=True).stdout.split('\0')
bad = []
for f in filter(None, new):
    try:
        bad += ['%s:%d' % (f, i) for i, x in enumerate(open(f, encoding='utf8'), 1) if BAD.search(x) and 'BAD =' not in x]
    except (UnicodeDecodeError, FileNotFoundError):
        pass
log = subprocess.run(['git', 'log', '-p', '--all', '--format=commit %h'], capture_output=True, text=True, errors='replace', check=True).stdout
at = ''
for x in log.splitlines():
    at = x if x.startswith('commit ') else at
    if x.startswith('+') and BAD.search(x):
        bad.append('history, ' + at)
if bad:
    sys.exit('Possible secret or private address (not shown here):\n  ' + '\n  '.join(sorted(set(bad))))
print('No secrets found.')
