---
name: field
description: Encargo inmutable en disco con prueba por línea. Usar en trabajos con varias reglas o que puedan cortarse.
---
`F="python3 .claude/skills/field/field.py"`

1. Si existe `.field/`, empezá con `$F resume`: muestra el encargo textual y qué línea falta. Si no, `$F start <<'EOF'` con el mensaje del usuario TEXTUAL y completo.
2. El encargo manda sobre cualquier otro documento del repo.
3. Trabajá vos directamente. Delegá con `$F run NOMBRE L5-L9 'COMANDO' 'tarea'` (en segundo plano, uno por parte) solo si hay partes independientes que no entran en tu contexto.
4. A medida que cumplís líneas: `$F prove L5-L9 'comando de test'`. Títulos, contexto y lo no comprobable: `$F note L1,L3 'motivo'`. Si algo no se cumplió, la nota lo dice.
5. Terminá con `$F close`. No digas completo si no imprime CERRADO.
