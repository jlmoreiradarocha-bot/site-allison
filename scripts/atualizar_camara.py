#!/usr/bin/env python3
"""
Atualizador automatico do site do Vereador Allison Sales (Santos/SP).

Consulta o portal publico da Camara Municipal de Santos (vereador ID 279),
adiciona novos Requerimentos, Indicacoes e Projetos de Lei em projetos.html
e atualiza os 6 contadores de numeros em index.html.

Uso:
  python scripts/atualizar_camara.py              # respeita trava de 12h
  python scripts/atualizar_camara.py --force      # ignora trava de 12h
  python scripts/atualizar_camara.py --dry-run    # simula sem gravar arquivos
"""

from __future__ import annotations

import argparse
import datetime
import html as html_lib
import json
import pathlib
import re
import sys
import urllib.parse
import urllib.request

HOST = "https://administrativo.camarasantos.sp.gov.br"
FILTRO_URL = f"{HOST}/dispositivo/customizado_publico/legislativo/busca_documento_pub/filtro.php"
DETALHES_URL = f"{HOST}/dispositivo/customizado_publico/legislativo/busca_documento_pub/detalhes.php?cod="
VEREADOR_ID = "279"
BRT = datetime.timezone(datetime.timedelta(hours=-3))

TIPOS = [
    ("1", "Requerimento"),
    ("3", "Indicação"),
    ("4", "Projeto"),
]

CAT_KEYWORDS = {
    "saude": [
        "saúde", "saude", "upa", "hospital", "médic", "medic", "sus", "ubs",
        "clínic", "clinic", "internação", "internacao", "enferm", "paciente",
        "vacin", "farmác", "farmac", "autis", "tea", "mental", "psicol",
        "odontol", "ambulân", "ambulan",
    ],
    "educacao": [
        "educação", "educacao", "escola", "ensino", "aluno", "professor",
        "creche", "ume", "univers", "língua", "lingua", "espanhol", "inglês",
        "ingles", "bibliotec", "estudant", "alfabet", "pedagog", "merenda",
    ],
    "seguranca": [
        "segurança", "seguranca", "guarda", "polícia", "policia", "gcm",
        "monitoramento", "câmera", "camera", "ilumina", "crime", "violênc",
        "violenc", "patrulh", "emergênc", "emergenc", "defesa civil", "alerta",
    ],
    "mobilidade": [
        "mobilidade", "trânsito", "transito", "cet", "ciclovia", "ciclofaixa",
        "ônibus", "onibus", "transporte", "semáforo", "semaforo", "estacionamento",
        "zona azul", "guincho", "veículo", "veiculo", "elétrico", "eletrico",
        "pedestre", "faixa", "avenida", "vlt", "motorista", "calçada", "calcada",
    ],
    "economia": [
        "imposto", "iptu", "iss", "tribut", "isenção", "isencao", "alvará",
        "alvara", "comércio", "comercio", "empresa", "empreend", "emprego",
        "renda", "taxa", "econôm", "econom", "turismo", "porto", "comerciante",
        "feira", "mei",
    ],
    "zeladoria": [
        "zeladoria", "praça", "praca", "parque", "lazer", "limpeza", "lixo",
        "contentor", "árvore", "arvore", "poda", "canal", "bueiro", "drenagem",
        "asfalto", "buraco", "tombamento", "patrimônio", "patrimonio", "orla",
        "praia", "jardim", "esporte", "cultura", "animal", "pet",
    ],
}


def strip_tags(s: str) -> str:
    s = re.sub(r"<[^>]+>", " ", s)
    s = html_lib.unescape(s)
    return re.sub(r"\s+", " ", s).strip()


def iso_date(br_date: str) -> str:
    m = re.match(r"^\s*(\d{2})/(\d{2})/(\d{4})\s*$", br_date or "")
    if not m:
        return ""
    return f"{m.group(3)}-{m.group(2)}-{m.group(1)}"


def extract_cod(url: str | None) -> str | None:
    if not url:
        return None
    m = re.search(r"cod=(\d+)|/10/14/(\d+)/", url)
    return (m.group(1) or m.group(2)) if m else None


def extract_num_year(text: str | None) -> str | None:
    if not text:
        return None
    m = re.search(r"(\d+)\s*/\s*(\d{4})", text)
    return f"{int(m.group(1))}/{m.group(2)}" if m else None


def truncate_clean(text: str, limit: int = 82) -> str:
    t = re.sub(r"\s+", " ", text).strip().rstrip(".,;:")
    if len(t) <= limit:
        return t
    cut = t[:limit].rsplit(" ", 1)[0].rstrip(".,;:-")
    return cut + "…"


def curto(ementa: str, tipo: str) -> str:
    t = re.sub(r"\s+", " ", ementa).strip()
    if tipo == "Requerimento":
        patterns = [
            r"^(?:Oficiar|Requer|Requerer)\s+ao\s+(?:Sr\.?\s*)?(?:Prefeito(?:\s+Municipal)?|Executivo(?:\s+Municipal)?)[,\s]*(?:solicitando|requerendo|convidando|para\s+que\s+informe|a\s+fim\s+de\s+que\s+informe|informando)?[,\s]*",
            r"^Nos\s+termos\s+do\s+art\.?\s*\d+[^,]*,\s*",
            r"^(?:Em\s+regime\s+de\s+urgência,?\s*)?(?:solicitando|requerendo|solicita|requer)\s+(?:ao\s+Executivo,?\s*)?",
        ]
        for pat in patterns:
            nt = re.sub(pat, "", t, count=1, flags=re.IGNORECASE).strip()
            if nt and nt != t:
                t = nt
    elif tipo == "Indicação":
        patterns = [
            r"^(?:Indica|Indicar|Oficiar)\s+ao\s+(?:Sr\.?\s*)?(?:Prefeito(?:\s+Municipal)?|Executivo(?:\s+Municipal)?)[,\s]*(?:a\s+necessidade\s+de|que\s+determine|no\s+sentido\s+de|estudos\s+para)?[,\s]*",
            r"^(?:a\s+|o\s+|os\s+|as\s+)(?=[A-Za-zÀ-ÿ])",
        ]
        for pat in patterns:
            nt = re.sub(pat, "", t, count=1, flags=re.IGNORECASE).strip()
            if nt and nt != t:
                t = nt
    if t:
        t = t[0].upper() + t[1:]
    return truncate_clean(t, 82)


def short_pl_title(ementa: str, num: str) -> str:
    # Look for quoted title or "Programa ..."
    m = re.search(r'[“"]([^”"]{4,55})[”"]', ementa)
    if m:
        return m.group(1).strip()
    m = re.search(r"Programa(?:\s+Municipal)?\s+(?:de\s+)?([^,.;]{4,50})", ementa, re.IGNORECASE)
    if m:
        return m.group(1).strip()
    cleaned = re.sub(
        r"^(?:Dispõe\s+sobre|Institui|Estabelece|Acrescenta|Altera|Autoriza|Cria)\s+(?:a\s+|o\s+|as\s+|os\s+)?",
        "",
        ementa.strip(),
        flags=re.IGNORECASE,
    )
    if cleaned:
        cleaned = cleaned[0].upper() + cleaned[1:]
        return truncate_clean(cleaned, 52)
    return f"Projeto {num}"


def classify_pl(ementa: str) -> str:
    low = ementa.lower()
    best_cat = "zeladoria"
    best_score = 0
    for cat_id, words in CAT_KEYWORDS.items():
        score = sum(1 for w in words if w in low)
        if score > best_score:
            best_score = score
            best_cat = cat_id
    return best_cat


def fetch_page(ano: int, tipo_id: str, offset: int) -> str:
    params = {
        "pesquisa_autor[ano]": str(ano),
        "pesquisa_autor[vereador]": VEREADOR_ID,
        "pesquisa_autor[tipo]": tipo_id,
        "pesquisa_autor[subtipo]": "",
    }
    if offset > 0:
        params["limite"] = str(offset)
    url = FILTRO_URL + "?" + urllib.parse.urlencode(params)
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": "Mozilla/5.0 (compatible; SiteAllisonUpdater/1.0)",
            "Accept": "text/html,application/xhtml+xml",
        },
    )
    with urllib.request.urlopen(req, timeout=25) as resp:
        raw = resp.read()
    return raw.decode("iso-8859-1", errors="replace")


def parse_tables(page_html: str, tipo_nome: str) -> list[dict]:
    results = []
    for table_html in re.findall(r'<table[^>]*table-bordered[^>]*>.*?</table>', page_html, re.S | re.I):
        m_cod = re.search(r'detalhes\.php\?cod=(\d+)', table_html)
        if not m_cod:
            continue
        cod = m_cod.group(1)
        m_cab = re.search(r"<strong>(.*?)</strong>", table_html, re.S | re.I)
        cab = strip_tags(m_cab.group(1)) if m_cab else ""

        def field(label: str) -> str:
            pat = rf"<th[^>]*>\s*{re.escape(label)}\s*</th>\s*<td[^>]*>(.*?)</td>"
            mf = re.search(pat, table_html, re.S | re.I)
            return strip_tags(mf.group(1)) if mf else ""

        num = field("Número:")
        data_br = field("Data:")

        m_em = re.search(r'<td[^>]*colspan=["\']4["\'][^>]*>(.*?)</td>', table_html, re.S | re.I)
        ementa = strip_tags(m_em.group(1)) if m_em else ""
        ementa = re.sub(r"^Ementa:\s*", "", ementa, flags=re.IGNORECASE).strip()

        m_pdf = re.search(r'''href=["'](/datafiles/[^"']+\.pdf)["']''', table_html, re.I)
        pdf = (HOST + m_pdf.group(1)) if m_pdf else ""

        results.append({
            "tipo": tipo_nome,
            "cod": cod,
            "cab": cab,
            "num": num,
            "data": data_br,
            "iso": iso_date(data_br),
            "ementa": ementa,
            "pdf": pdf,
        })
    return results


def fmt_br_int(n: int) -> str:
    return f"{n:,}".replace(",", ".")


def update_index_counts(index_path: pathlib.Path, n_ind: int, n_req: int, n_pl: int, dry_run: bool) -> bool:
    s = index_path.read_text(encoding="utf-8")
    orig = s
    f_ind = fmt_br_int(n_ind)
    f_req = fmt_br_int(n_req)
    f_pl = fmt_br_int(n_pl)

    s = re.sub(r"(<b>)[\d.]+(</b><span>indicações enviadas)", rf"\g<1>{f_ind}\2", s)
    s = re.sub(r"(<b>)[\d.]+(</b><span>requerimentos de informação)", rf"\g<1>{f_req}\2", s)
    s = re.sub(r"(<b>)[\d.]+(</b><span>projetos de lei e leis)", rf"\g<1>{f_pl}\2", s)
    s = re.sub(r'(#pl"[^>]*>Projetos de Lei <span>)[\d.]+', rf"\g<1>{f_pl}", s)
    s = re.sub(r'(#req"[^>]*>Requerimentos <span>)[\d.]+', rf"\g<1>{f_req}", s)
    s = re.sub(r'(#ind"[^>]*>Indicações <span>)[\d.]+', rf"\g<1>{f_ind}", s)

    changed = s != orig
    if changed and not dry_run:
        index_path.write_text(s, encoding="utf-8")
    return changed


def main() -> int:
    parser = argparse.ArgumentParser(description="Atualiza proposituras da Camara de Santos no site.")
    parser.add_argument("--force", action="store_true", help="Ignora a trava de 12 horas.")
    parser.add_argument("--dry-run", action="store_true", help="Apenas simula e exibe o que mudaria.")
    parser.add_argument("--anos", type=str, default="", help="Anos separados por virgula (ex: 2025,2026).")
    args = parser.parse_args()

    root = pathlib.Path(__file__).resolve().parent.parent
    proj_path = root / "projetos.html"
    idx_path = root / "index.html"

    proj_html = proj_path.read_text(encoding="utf-8")
    m = re.search(r'(<script id="data" type="application/json">)(.*?)(</script>)', proj_html, re.S)
    if not m:
        print("ERRO: bloco <script id='data'> nao encontrado em projetos.html", file=sys.stderr)
        return 1

    D = json.loads(m.group(2))
    agora = datetime.datetime.now(BRT)

    # Trava de 12 horas (mesma regra aprovada originalmente)
    if not args.force and D.get("checado"):
        try:
            t = datetime.datetime.fromisoformat(D["checado"])
            if t.tzinfo is None:
                t = t.replace(tzinfo=BRT)
            if agora - t < datetime.timedelta(hours=12):
                print(f"JA_FEITO (ultima checagem em {D['checado']}; use --force para rodar agora)")
                return 0
        except ValueError:
            pass

    secs = {s["id"]: s for s in D["secs"]}
    cats = {c["id"]: c for c in D["cats"]}

    known_req_cods = {extract_cod(i.get("url")) for i in secs["req"].get("items", [])}
    known_req_nums = {extract_num_year(i.get("t")) for i in secs["req"].get("items", [])}
    known_ind_cods = {extract_cod(i.get("url")) for i in secs["ind"].get("items", [])}
    known_ind_nums = {extract_num_year(i.get("t")) for i in secs["ind"].get("items", [])}
    known_pl_cods = set()
    known_pl_nums = set()
    for c in D["cats"]:
        for p in c.get("pls", []):
            known_pl_cods.add(extract_cod(p.get("pdf")))
            known_pl_nums.add(extract_num_year(p.get("n")))

    if args.anos:
        anos = [int(a.strip()) for a in args.anos.split(",") if a.strip()]
    else:
        anos = [agora.year]
        if agora.month == 1 and agora.year > 2025:
            anos.append(agora.year - 1)

    added_req = []
    added_ind = []
    added_pl = []

    for ano in anos:
        for tipo_id, tipo_nome in TIPOS:
            for pag in range(25):
                offset = pag * 20
                try:
                    page_html = fetch_page(ano, tipo_id, offset)
                except Exception as exc:
                    print(f"ERRO ao consultar Camara (ano={ano}, tipo={tipo_nome}, offset={offset}): {exc}", file=sys.stderr)
                    return 2

                rows = parse_tables(page_html, tipo_nome)
                if not rows:
                    break

                novos_na_pagina = 0
                for r in rows:
                    cod = r["cod"]
                    ny = extract_num_year(r["num"])

                    if tipo_nome == "Requerimento":
                        if cod in known_req_cods or (ny and ny in known_req_nums):
                            continue
                        known_req_cods.add(cod)
                        if ny:
                            known_req_nums.add(ny)
                        item = {
                            "t": f"Requerimento {r['num']}: {curto(r['ementa'], 'Requerimento')}",
                            "url": f"{DETALHES_URL}{cod}",
                            "d": r["iso"],
                        }
                        added_req.append(item)
                        novos_na_pagina += 1

                    elif tipo_nome == "Indicação":
                        if cod in known_ind_cods or (ny and ny in known_ind_nums):
                            continue
                        known_ind_cods.add(cod)
                        if ny:
                            known_ind_nums.add(ny)
                        item = {
                            "t": f"Indicação {r['num']}: {curto(r['ementa'], 'Indicação')}",
                            "url": f"{DETALHES_URL}{cod}",
                            "d": r["iso"],
                        }
                        added_ind.append(item)
                        novos_na_pagina += 1

                    elif tipo_nome == "Projeto":
                        cab_low = r["cab"].lower()
                        # Apenas Projeto de Lei e Projeto de Lei Complementar
                        if "projeto de lei" not in cab_low:
                            continue
                        if cod in known_pl_cods or (ny and ny in known_pl_nums):
                            continue
                        known_pl_cods.add(cod)
                        if ny:
                            known_pl_nums.add(ny)
                        prefix = "PLC" if "complementar" in cab_low else "PL"
                        cat_id = classify_pl(r["ementa"])
                        pl_obj = {
                            "n": f"{prefix} {r['num']}",
                            "t": short_pl_title(r["ementa"], r["num"]),
                            "r": r["ementa"],
                            "v": "",
                            "ig": "",
                            "pdf": r["pdf"] or f"{DETALHES_URL}{cod}",
                            "d": r["iso"],
                        }
                        added_pl.append((cat_id, pl_obj))
                        novos_na_pagina += 1

                if novos_na_pagina == 0:
                    break

    total_novos = len(added_req) + len(added_ind) + len(added_pl)
    if total_novos == 0:
        # Ainda assim garante que os numeros do index.html estao sincronizados
        n_ind = len(secs["ind"]["items"])
        n_req = len(secs["req"]["items"])
        n_pl = sum(len(c["pls"]) for c in D["cats"])
        idx_changed = update_index_counts(idx_path, n_ind, n_req, n_pl, args.dry_run)
        print(f"SEM_NOVIDADES (ind={n_ind}, req={n_req}, pl={n_pl}, index_ajustado={idx_changed})")
        return 0

    # Adiciona novos itens
    secs["req"]["items"].extend(added_req)
    secs["ind"]["items"].extend(added_ind)
    for cat_id, pl_obj in added_pl:
        cats[cat_id]["pls"].insert(0, pl_obj)

    D["checado"] = agora.replace(minute=0, second=0, microsecond=0).isoformat()

    n_ind = len(secs["ind"]["items"])
    n_req = len(secs["req"]["items"])
    n_pl = sum(len(c["pls"]) for c in D["cats"])

    print(
        f"ATUALIZADO: +{len(added_ind)} indicacoes, +{len(added_req)} requerimentos, +{len(added_pl)} projetos de lei"
    )
    print(f"TOTAIS: ind={n_ind}, req={n_req}, pl={n_pl}")
    for x in added_req[:5]:
        print("  [REQ]", x["d"], x["t"])
    for x in added_ind[:5]:
        print("  [IND]", x["d"], x["t"])
    for cat_id, x in added_pl:
        print(f"  [PL -> {cat_id}]", x["d"], x["n"], "-", x["t"])

    if args.dry_run:
        print("DRY_RUN: nenhum arquivo alterado.")
        return 0

    raw_json = json.dumps(D, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
    new_proj_html = proj_html[: m.start(2)] + raw_json + proj_html[m.end(2) :]
    proj_path.write_text(new_proj_html, encoding="utf-8")

    update_index_counts(idx_path, n_ind, n_req, n_pl, dry_run=False)
    print("Arquivos projetos.html e index.html atualizados com sucesso.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
