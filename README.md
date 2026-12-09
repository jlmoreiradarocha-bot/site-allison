# Site Vereador Allison Sales (Santos/SP)

Site institucional e portal legislativo do Vereador Allison Sales, com atualizacao automatica de proposituras da Camara Municipal de Santos.

## Estrutura publica

- `index.html`: site institucional principal (apresentacao, numeros do mandato, atuacao, galeria, redes sociais e formulario de demandas).
- `projetos.html`: portal legislativo com Projetos de Lei, Requerimentos e Indicacoes, busca por palavra e filtro por periodo.
- `assets/fundo-allison-sales.jpg`: imagem de fundo do portal legislativo.
- `scripts/atualizar_camara.py`: script Python sem dependencias externas que consulta o portal publico da Camara de Santos (vereador ID 279) e atualiza `projetos.html` e os contadores de `index.html`.
- `.github/workflows/site.yml`: automacao no GitHub Actions que roda toda quarta e sexta as 12h (horario de Brasilia) e publica automaticamente no GitHub Pages.

## Como testar localmente

```powershell
python -m http.server 8080
```

Abra `http://127.0.0.1:8080` no navegador.

## Como atualizar manualmente

```powershell
python scripts/atualizar_camara.py --force
```
