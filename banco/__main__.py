"""Uso:
    python -m banco              coleta os meses pendentes e abre o dashboard
    python -m banco configurar   grava usuário e senha no cofre do sistema
    python -m banco coletar [--tudo]
    python -m banco painel       abre o dashboard sem coletar
    python -m banco importar ARQUIVO.html [...]
    python -m banco resumo       imprime o saldo no terminal
"""
from __future__ import annotations

import argparse
import getpass

from . import config


def fmt(seg: int) -> str:
    sinal = "-" if seg < 0 else ""
    seg = abs(seg)
    return f"{sinal}{seg // 3600:02d}:{seg % 3600 // 60:02d}:{seg % 60:02d}"


def resumo() -> None:
    from .servidor import dados

    d = dados()
    if not d["meses"]:
        print("Nenhum mês coletado ainda.")
        return
    print(f"{'Mês':<8} {'Saldo sist.':>12} {'Excedente':>11} {'Saldo real':>12} {'Acum. real':>12}")
    for m in d["meses"]:
        print(f"{m['mes']:02d}/{m['ano']} {fmt(m['saldo_mes_sistema']):>12} {fmt(m['excedente']):>11} "
              f"{fmt(m['saldo_mes_real']):>12} {fmt(m['saldo_acumulado_real']):>12}")
    t = d["totais"]
    print(f"\nSaldo acumulado no sistema: {fmt(t['saldo_acumulado_sistema'])}")
    print(f"Horas acima do limite diário: {fmt(t['excedente_total'])} em {t['dias_com_excedente']} dias")
    print(f"Saldo acumulado real:       {fmt(t['saldo_acumulado_real'])}")


def main() -> None:
    ap = argparse.ArgumentParser(prog="python -m banco")
    sub = ap.add_subparsers(dest="cmd")
    sub.add_parser("configurar")
    c = sub.add_parser("coletar")
    c.add_argument("--tudo", action="store_true", help="recoleta todos os meses")
    sub.add_parser("painel")
    i = sub.add_parser("importar")
    i.add_argument("arquivos", nargs="+")
    sub.add_parser("resumo")
    args = ap.parse_args()
    cfg = config.carregar()

    if args.cmd == "configurar":
        usuario = input("Usuário da intranet: ").strip()
        senha = getpass.getpass("Senha (não aparece ao digitar): ")
        config.salvar_credenciais(usuario, senha)
        print("Credenciais gravadas no cofre do sistema.")
    elif args.cmd == "coletar":
        from .coleta import coletar

        coletar(tudo=args.tudo)
        resumo()
    elif args.cmd == "importar":
        from .coleta import importar

        importar(args.arquivos)
    elif args.cmd == "resumo":
        resumo()
    else:
        from .servidor import servir

        if args.cmd is None:
            from .coleta import coletar

            try:
                coletar()
            except SystemExit as e:
                print(f"Coleta falhou: {e}\nAbrindo o dashboard com os dados já salvos.")
        servir(cfg.porta)


if __name__ == "__main__":
    main()
