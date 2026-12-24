"""Dump exact cli.py lines that carry Spanish labels for core commands."""
import sys

src = open(r"C:\Users\juane\.openclaw\workspace\mission-control\backend\cli.py", encoding="utf-8").read().split("\n")
keys = [
    'Table(title="Conciencia health")', 'add_row("Base de datos"', 'add_row("Leads"', 'add_row("Agentes"',
    'add_row("Embeddings"', 'Table(title="Misiones', 'Table(title="Sistema', 'Total misiones', 'espera(n)',
    'Table(title="Conciencia status', 'Table(title=f"Missions', 'Table(title="Conciencia doctor',
    'add_column("Capacidad', 'add_column("Campo', 'Capacidad", "Estado", "Raz', 'for col in ("Nombre"',
    'Siguiente:', 'planeada', 'creada', 'Table(title="Detected AI', 'No hay runtimes',
    'add_row("Estado"', 'add_column("Estado"', 'add_row("Agentes"', 'add_row("Runs"',
]
for i, line in enumerate(src):
    s = line.strip()
    if any(k in line for k in keys):
        print(i + 1, repr(s)[:190])
