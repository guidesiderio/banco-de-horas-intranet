/* Retrospectiva do período numa página A4, desenhada em vetor com o jsPDF.
   A página carrega este arquivo e vendor/jspdf.umd.min.js só quando alguém pede o PDF.
   Medidas em milímetros; tamanhos de fonte em pontos, como o jsPDF espera. */
(function () {
  "use strict";

  const COR = {
    papel: [243, 238, 223], grade: [230, 223, 203], linha: [214, 206, 184], tinta: [35, 33, 28],
    tinta2: [92, 87, 75], mostarda: [242, 194, 48], clara: [247, 226, 162], hachura: [184, 176, 158],
    neg: [178, 58, 42],
  };
  const MESES = ["jan", "fev", "mar", "abr", "mai", "jun", "jul", "ago", "set", "out", "nov", "dez"];
  const MENOS = "−";
  const X0 = 16, X1 = 194, LARG = X1 - X0;

  const p2 = n => String(n).padStart(2, "0");
  function fmt(seg, sinal = false, segundos = true) {
    const neg = seg < 0; seg = Math.abs(Math.round(seg));
    const h = Math.floor(seg / 3600), m = Math.floor(seg % 3600 / 60), s = seg % 60;
    const corpo = segundos ? `${p2(h)}:${p2(m)}:${p2(s)}` : `${p2(h)}:${p2(m)}`;
    return (neg ? MENOS : (sinal && seg > 0 ? "+" : "")) + corpo;
  }
  const hm = seg => `${Math.floor(Math.abs(seg) / 3600)}h${p2(Math.floor(Math.abs(seg) % 3600 / 60))}`;
  const rotulo = m => `${MESES[m.mes - 1]}/${String(m.ano).slice(2)}`;
  const dataDia = (m, dia) => `${p2(dia)}/${p2(m.mes)}/${String(m.ano).slice(2)}`;
  const barraTexto = (frac, largura = 12) => {
    const f = Math.max(0, Math.min(1, frac)), n = Math.round(f * largura);
    return `[${"|".repeat(n)}${"-".repeat(largura - n)}] ${Math.round(f * 100)}%`;
  };

  function base64(buf) {
    const b = new Uint8Array(buf);
    let s = "";
    for (let i = 0; i < b.length; i += 0x8000) s += String.fromCharCode.apply(null, b.subarray(i, i + 0x8000));
    return btoa(s);
  }

  // As duas fontes vêm uma vez por página; se a busca falhar, a próxima tentativa busca de novo
  let fontes = null;
  function carregarFontes() {
    fontes ??= Promise.all(["regular", "bold"].map(async peso => {
      const r = await fetch(`vendor/fonts/jetbrains-mono-${peso}.ttf`);
      if (!r.ok) throw new Error(`fonte ${peso}: resposta ${r.status}`);
      return base64(await r.arrayBuffer());
    })).catch(e => { fontes = null; throw e; });
    return fontes;
  }

  function nomeArquivo(dados) {
    const ms = dados.meses, a = ms[0], b = ms[ms.length - 1];
    return `retrospectiva-banco-de-horas-${a.ano}-${p2(a.mes)}-a-${b.ano}-${p2(b.mes)}.pdf`;
  }

  // Números do período que a tela calcula em vários lugares, reunidos aqui
  function resumir(dados) {
    const ms = dados.meses, t = dados.totais;
    const dias = ms.flatMap(m => m.dias.map(d => ({ m, d })));
    const trabalhados = dias.filter(({ d }) => d.batidas.length > 0);
    const semSaida = ms.flatMap(m => m.dias_sem_saida.map(n => ({ m, dia: n })));
    const porReal = [...ms].sort((a, b) => b.saldo_mes_real - a.saldo_mes_real);
    const maisExcedente = [...ms].sort((a, b) => b.excedente - a.excedente)[0];
    const maisLongo = trabalhados.reduce((a, b) => (b.d.bruto > a.d.bruto ? b : a), trabalhados[0] || null);
    const n = trabalhados.length || 1;
    return {
      ms, t, trabalhados: trabalhados.length, semSaida,
      melhor: porReal[0], pior: porReal[porReal.length - 1], maisExcedente, maisLongo,
      mediaBruto: trabalhados.reduce((s, { d }) => s + d.bruto, 0) / n,
      mediaSistema: trabalhados.reduce((s, { d }) => s + d.trabalhado_sistema, 0) / n,
      comSaida: trabalhados.length - t.dias_sem_saida,
      periodo: ms.length === 1 ? rotulo(ms[0]) : `${rotulo(ms[0])} a ${rotulo(ms[ms.length - 1])}`,
      maisCedo: trabalhados.reduce((a, b) => (b.d.batidas[0] < a.d.batidas[0] ? b : a), trabalhados[0] || null),
      // Saída é a última batida de um dia fechado (número par de batidas)
      maisTarde: trabalhados.filter(({ d }) => !d.em_aberto && d.batidas.length % 2 === 0)
        .reduce((a, b) => (!a || b.d.batidas.at(-1) > a.d.batidas.at(-1) ? b : a), null),
    };
  }

  function desenhista(doc) {
    const d = {
      preencher: c => doc.setFillColor(...c),
      tracar: c => doc.setDrawColor(...c),
      texto: c => doc.setTextColor(...c),
      fonte(peso, tam, cor = COR.tinta) { doc.setFont("JBM", peso); doc.setFontSize(tam); d.texto(cor); },
      larg: s => doc.getTextWidth(s),
      // Painel com borda e sombra dura, como no site
      painel(x, y, w, h, { sombra = 1.1, fundo = COR.papel, borda = 0.45 } = {}) {
        if (sombra) { d.preencher(COR.tinta); doc.rect(x + sombra, y + sombra, w, h, "F"); }
        d.preencher(fundo); d.tracar(COR.tinta); doc.setLineWidth(borda); doc.rect(x, y, w, h, "FD");
      },
      // Aba no canto do painel: palavra em caixa alta e um complemento
      aba(x, y, forte, resto = "") {
        d.fonte("bold", 6.4); const wf = d.larg(forte.toUpperCase());
        d.fonte("normal", 6.4); const wr = resto ? d.larg(" " + resto) : 0;
        d.preencher(COR.papel); d.tracar(COR.tinta); doc.setLineWidth(0.45);
        doc.rect(x, y, wf + wr + 4, 4.8, "FD");
        d.fonte("bold", 6.4); doc.text(forte.toUpperCase(), x + 2, y + 3.3);
        if (resto) { d.fonte("normal", 6.4); doc.text(" " + resto, x + 2 + wf, y + 3.3); }
      },
      // Linhas diagonais dentro do retângulo, cortadas nas bordas
      hachura(x, y, w, h, passo = 0.9, cor = COR.tinta, esp = 0.16) {
        if (w <= 0 || h <= 0) return;
        d.tracar(cor); doc.setLineWidth(esp);
        for (let t = -h; t < w; t += passo) {
          const u0 = Math.max(0, -t), u1 = Math.min(h, w - t);
          if (u1 > u0) doc.line(x + t + u0, y + h - u0, x + t + u1, y + h - u1);
        }
      },
      // Selo numerado com o título da seção sublinhado
      titulo(num, texto, y) {
        d.preencher(COR.mostarda); d.tracar(COR.tinta); doc.setLineWidth(0.35);
        doc.rect(X0, y - 3.7, 7.2, 4.9, "FD");
        d.fonte("bold", 7.2); doc.text(num, X0 + 3.6, y - 0.1, { align: "center" });
        d.fonte("bold", 9.6); const tx = texto.toUpperCase(); doc.text(tx, X0 + 9.8, y);
        doc.setLineWidth(0.55); doc.line(X0, y + 2.3, X0 + 9.8 + d.larg(tx) + 1, y + 2.3);
      },
    };
    return d;
  }

  function folha(doc, d, r, opcoes) {
    d.preencher(COR.papel); doc.rect(0, 0, 210, 297, "F");
    d.tracar(COR.grade); doc.setLineWidth(0.12);
    for (let x = 0; x <= 210; x += 6) doc.line(x, 0, x, 297);
    for (let y = 0; y <= 297; y += 6) doc.line(0, y, 210, y);
    d.tracar(COR.tinta); doc.setLineWidth(0.3); doc.rect(9, 11, 192, 276, "S");
    doc.setLineWidth(0.9);
    doc.line(7.5, 9.5, 12, 9.5); doc.line(7.5, 9.5, 7.5, 14);
    doc.line(202.5, 288.5, 198, 288.5); doc.line(202.5, 288.5, 202.5, 284);
    d.fonte("normal", 6, COR.tinta2);
    doc.text("PROJETO: BANCO-DE-HORAS-REAL", 11, 8.3);
    doc.text(`RETROSPECTIVA: ${r.periodo.toUpperCase()}`, 199, 8.3, { align: "right" });
    doc.text("FONTE: INTRANET TJ-PI, REGISTRO DE FREQUÊNCIA", 11, 292);
    doc.text(`GERADO EM ${opcoes.geradoEm}`, 199, 292, { align: "right" });
  }

  function cabecalho(doc, d, r, opcoes) {
    const y = 17;
    d.preencher(COR.tinta); doc.rect(X0 + 0.8, y + 0.8, 9, 9, "F");
    d.preencher(COR.mostarda); d.tracar(COR.tinta); doc.setLineWidth(0.45); doc.rect(X0, y, 9, 9, "FD");
    const cx = X0 + 4.5, cy = y + 4.5;
    doc.setLineWidth(0.4); doc.circle(cx, cy, 2.9, "S");
    doc.line(cx, cy - 1.8, cx, cy); doc.line(cx, cy, cx + 1.4, cy + 0.8);
    d.fonte("bold", 13); doc.text("Banco de horas real", X0 + 12.5, y + 4.2);
    const n = r.ms.length;
    d.fonte("normal", 7.4, COR.tinta2);
    doc.text(n === 1 ? `Retrospectiva de ${r.periodo}` : `Retrospectiva de ${r.periodo}, ${n} meses`, X0 + 12.5, y + 8.4);
    d.fonte("normal", 6.2, COR.tinta2); doc.text(opcoes.rotulo.toUpperCase(), X1, y + 3.2, { align: "right" });
    d.fonte("bold", 9.4); doc.text(opcoes.quem, X1, y + 7.6, { align: "right" });
    doc.setLineWidth(0.6); d.tracar(COR.tinta); doc.line(X0, 30, X1, 30);
  }

  function saldo(doc, d, r) {
    const t = r.t, n = r.ms.length;
    d.titulo("01", "Saldo do período", 37);
    const x = X0, y = 43, w = 106, h = 50;
    d.painel(x, y, w, h);
    d.aba(x, y, "Real", "com todas as horas trabalhadas");
    d.fonte("normal", 7, COR.tinta2);
    doc.text(`Seu saldo somando ${n} ${n === 1 ? "mês" : "meses"}`, x + 4, y + 10.5);
    const real = t.saldo_acumulado_real;
    d.fonte("bold", 30, real < 0 ? COR.neg : COR.tinta); doc.text(fmt(real, true), x + 3.4, y + 22.5);
    d.fonte("bold", 8.4);
    const faixa = `a intranet mostra ${fmt(t.saldo_acumulado_sistema, true)}`;
    d.preencher(COR.mostarda); d.tracar(COR.tinta); doc.setLineWidth(0.35);
    doc.rect(x + 4, y + 26.5, d.larg(faixa) + 5, 6.2, "FD");
    doc.text(faixa, x + 6.5, y + 30.8);
    const frase = `A diferença são ${hm(t.excedente_total)} que você trabalhou além de 5h por dia, em `
      + `${t.dias_com_excedente} dias, e que a intranet descartou. `
      + (real >= 0 ? "Com essas horas de volta, o período fecha no positivo."
        : `Mesmo com essas horas, faltam ${hm(real)} para zerar.`);
    d.fonte("normal", 7.2);
    doc.text(doc.splitTextToSize(frase, w - 8), x + 4, y + 38.6, { lineHeightFactor: 1.35 });

    const kx = X0 + 112, kw = X1 - kx, kh = 11.3;
    const itens = [
      ["Meses no positivo", `${t.meses_positivos} de ${n}`, t.meses_positivos / n],
      ["Dias acima de 5h", `${t.dias_com_excedente} de ${r.trabalhados}`, r.trabalhados ? t.dias_com_excedente / r.trabalhados : 0],
      ["Dias com saída batida", `${r.comSaida} de ${r.trabalhados}`, r.trabalhados ? r.comSaida / r.trabalhados : 0],
      ["Horas contadas", `${hm(t.trabalhadas_sistema)} de ${hm(t.trabalhadas_real)}`,
        t.trabalhadas_real ? t.trabalhadas_sistema / t.trabalhadas_real : 0],
    ];
    itens.forEach(([nome, valor, frac], i) => {
      const yy = y + i * (kh + 1.6);
      d.painel(kx, yy, kw, kh, { sombra: 0, borda: 0.35 });
      d.fonte("normal", 6.2, COR.tinta2); doc.text(nome, kx + 2.5, yy + 4.3);
      d.fonte("bold", 7.6); doc.text(valor, kx + kw - 2.5, yy + 4.4, { align: "right" });
      d.fonte("normal", 6.8); doc.text(barraTexto(frac), kx + 2.5, yy + 8.9);
    });
  }

  function passoEixo(faixa) {
    for (const p of [0.5, 1, 2, 4, 5, 10, 20, 25, 50, 100, 200, 500]) if (p * 4 >= faixa) return p;
    return 1000;
  }

  function grafico(doc, d, r) {
    const ms = r.ms, n = ms.length;
    d.titulo("02", "Mês a mês", 102);
    const x = X0, y = 108, w = LARG, h = 48;
    d.painel(x, y, w, h);
    d.aba(x, y, "Saldo", "de cada mês, em horas");
    // Legenda à direita da aba
    let lx = x + 4, ly = y + 10;
    const legenda = (desenho, texto) => {
      desenho(lx, ly - 2.4); d.fonte("normal", 6.2); doc.text(texto, lx + 5, ly); lx += 5 + d.larg(texto) + 6;
    };
    legenda((a, b) => { d.preencher(COR.papel); doc.rect(a, b, 3.4, 2.8, "F"); d.hachura(a, b, 3.4, 2.8, 0.8); d.tracar(COR.tinta); doc.setLineWidth(0.3); doc.rect(a, b, 3.4, 2.8, "S"); },
      "Intranet, com limite de 5h por dia");
    legenda((a, b) => { d.preencher(COR.mostarda); d.tracar(COR.tinta); doc.setLineWidth(0.3); doc.rect(a, b, 3.4, 2.8, "FD"); },
      "Real, sem limite");
    legenda((a, b) => { d.tracar(COR.tinta); doc.setLineWidth(0.45); doc.setLineDashPattern([1, 0.7], 0); doc.line(a, b + 1.4, a + 4, b + 1.4); doc.setLineDashPattern([], 0); },
      `Saldo geral, acumulado: ${fmt(ms[n - 1].saldo_acumulado_real, true, false)}`);

    const sist = ms.map(m => m.saldo_mes_sistema / 3600), real = ms.map(m => m.saldo_mes_real / 3600);
    const acum = ms.map(m => m.saldo_acumulado_real / 3600);
    const todos = [0, ...sist, ...real, ...acum];
    const passo = passoEixo(Math.max(...todos) - Math.min(...todos));
    const ymin = Math.floor(Math.min(...todos) / passo) * passo;
    let ymax = Math.ceil(Math.max(...todos) / passo) * passo;
    if (ymax === ymin) ymax += passo;
    const cx0 = x + 15, cx1 = x + w - 5, cy0 = y + 15, cy1 = y + h - 7.5;
    const Y = v => cy1 - (v - ymin) / (ymax - ymin) * (cy1 - cy0);

    for (let v = ymin; v <= ymax + 1e-9; v += passo) {
      d.tracar(COR.linha); doc.setLineWidth(0.15); doc.line(cx0, Y(v), cx1, Y(v));
      d.fonte("normal", 5.6, COR.tinta2); doc.text(`${Number(v.toFixed(1))}h`, cx0 - 1.6, Y(v) + 0.9, { align: "right" });
    }
    d.tracar(COR.tinta); doc.setLineWidth(0.5);
    doc.line(cx0, cy0 - 1, cx0, cy1); doc.line(cx0, Y(0), cx1, Y(0));

    const gw = (cx1 - cx0) / n, bw = Math.min(gw * 0.3, 6);
    const centro = i => cx0 + gw * (i + 0.5);
    ms.forEach((m, i) => {
      const barra = (v, bx, estilo) => {
        const top = Math.min(Y(v), Y(0)), alt = Math.abs(Y(v) - Y(0));
        if (alt < 0.05) return;
        if (estilo === "hach") { d.preencher(COR.papel); doc.rect(bx, top, bw, alt, "F"); d.hachura(bx, top, bw, alt, 0.85); }
        else { d.preencher(COR.mostarda); doc.rect(bx, top, bw, alt, "F"); }
        d.tracar(COR.tinta); doc.setLineWidth(0.3); doc.rect(bx, top, bw, alt, "S");
      };
      barra(sist[i], centro(i) - bw - 0.3, "hach");
      barra(real[i], centro(i) + 0.3, "real");
    });
    d.tracar(COR.tinta); doc.setLineWidth(0.45); doc.setLineDashPattern([1.2, 0.8], 0);
    for (let i = 1; i < n; i++) doc.line(centro(i - 1), Y(acum[i - 1]), centro(i), Y(acum[i]));
    doc.setLineDashPattern([], 0);
    ms.forEach((m, i) => {
      d.preencher(COR.papel); d.tracar(COR.tinta); doc.setLineWidth(0.35);
      doc.rect(centro(i) - 0.7, Y(acum[i]) - 0.7, 1.4, 1.4, "FD");
    });

    const pular = Math.ceil(n / 12);
    d.fonte("normal", 5.6, COR.tinta2);
    ms.forEach((m, i) => {
      if ((n - 1 - i) % pular === 0) doc.text(rotulo(m), centro(i), cy1 + 4, { align: "center" });
    });
  }

  function destaques(doc, d, r) {
    d.titulo("03", "Destaques", 164);
    // Com um mês só, melhor e pior mês não dizem nada; os cartões do fim da lista ocupam o lugar
    const cartoes = [];
    if (r.ms.length > 1) {
      cartoes.push(["Melhor mês", rotulo(r.melhor), `real ${fmt(r.melhor.saldo_mes_real, true, false)}`, false]);
      cartoes.push(["Pior mês", rotulo(r.pior), `real ${fmt(r.pior.saldo_mes_real, true, false)}`, r.pior.saldo_mes_real < 0]);
      cartoes.push(["Mais horas acima de 5h", rotulo(r.maisExcedente), hm(r.maisExcedente.excedente), false]);
    }
    if (r.maisLongo) {
      cartoes.push(["Dia mais longo", dataDia(r.maisLongo.m, r.maisLongo.d.dia), `${hm(r.maisLongo.d.bruto)} entre batidas`, false]);
    }
    cartoes.push(["Média por dia trabalhado", hm(r.mediaBruto), `intranet conta ${hm(r.mediaSistema)}`, false]);
    const ultimo = r.semSaida[r.semSaida.length - 1];
    cartoes.push(["Dias sem batida de saída", String(r.semSaida.length),
      ultimo ? `último em ${dataDia(ultimo.m, ultimo.dia)}` : "nenhum no período", r.semSaida.length > 0]);
    const hora = s => `${p2(Math.floor(s / 3600))}:${p2(Math.floor(s % 3600 / 60))}`;
    if (r.maisCedo) {
      cartoes.push(["Entrada mais cedo", hora(r.maisCedo.d.batidas[0]), `em ${dataDia(r.maisCedo.m, r.maisCedo.d.dia)}`, false]);
    }
    if (r.maisTarde) {
      cartoes.push(["Saída mais tarde", hora(r.maisTarde.d.batidas.at(-1)), `em ${dataDia(r.maisTarde.m, r.maisTarde.d.dia)}`, false]);
    }
    cartoes.push(["Dias trabalhados", String(r.trabalhados), r.ms.length === 1 ? `em ${r.periodo}` : `em ${r.ms.length} meses`, false]);

    const cw = (LARG - 2 * 4) / 3, ch = 13;
    cartoes.slice(0, 6).forEach(([nome, valor, detalhe, alerta], i) => {
      const cx = X0 + (i % 3) * (cw + 4), cy = 169 + Math.floor(i / 3) * (ch + 3);
      d.painel(cx, cy, cw, ch, { sombra: 0.7, borda: 0.35 });
      if (alerta) { d.preencher(COR.neg); doc.rect(cx, cy, 1.4, ch, "F"); }
      d.fonte("normal", 5.8, COR.tinta2); doc.text(nome.toUpperCase(), cx + 3.4, cy + 4.6);
      d.fonte("bold", 9.4, alerta ? COR.neg : COR.tinta); doc.text(valor, cx + 3.4, cy + 10);
      d.fonte("normal", 6.2, COR.tinta2);
      doc.text(detalhe, cx + cw - 2.6, cy + 10, { align: "right", maxWidth: cw - 6 - d.larg(valor) });
    });
  }

  function tabela(doc, d, r) {
    const ms = r.ms, t = r.t, n = ms.length;
    d.titulo("04", "Consolidado", 207);
    const topo = 212, fim = 264;
    const duas = n > 12;
    const linhasPorColuna = duas ? Math.ceil(n / 2) : n;
    const cabH = 5.4, totH = 6;
    const lh = Math.min(6, (fim - topo - cabH - totH) / linhasPorColuna);
    const fs = Math.max(5.6, Math.min(7.2, lh * 1.5));
    const escala = Math.max(1, ...ms.map(m => Math.abs(m.saldo_mes_real)));
    const cor = v => (v < 0 ? COR.neg : COR.tinta);

    // [título, largura, alinhamento, valor(m), cor(m)]
    const colunas = duas ? [
      ["Mês", 14, "left", m => rotulo(m)],
      ["Intranet", 17.5, "right", m => fmt(m.saldo_mes_sistema, true, false), m => cor(m.saldo_mes_sistema)],
      ["Acima 5h", 17.5, "right", m => (m.excedente ? fmt(m.excedente, true, false) : "")],
      ["Real", 17.5, "right", m => fmt(m.saldo_mes_real, true, false), m => cor(m.saldo_mes_real)],
      ["Geral", 19.5, "right", m => fmt(m.saldo_acumulado_real, true, false), m => cor(m.saldo_acumulado_real)],
    ] : [
      ["Mês", 18, "left", m => rotulo(m)],
      ["Intranet", 25, "right", m => fmt(m.saldo_mes_sistema, true), m => cor(m.saldo_mes_sistema)],
      ["Acima de 5h", 25, "right", m => (m.excedente ? fmt(m.excedente, true) : "")],
      ["Real do mês", 25, "right", m => fmt(m.saldo_mes_real, true), m => cor(m.saldo_mes_real)],
      ["Posição", 42, "barra"],
      ["Saldo geral", 26, "right", m => fmt(m.saldo_acumulado_real, true), m => cor(m.saldo_acumulado_real)],
      ["Sem saída", 17, "right", m => (m.dias_sem_saida.length ? String(m.dias_sem_saida.length) : ""), () => COR.neg],
    ];
    const larguraBloco = colunas.reduce((s, c) => s + c[1], 0);
    const blocos = duas ? 2 : 1, vao = duas ? LARG - 2 * larguraBloco : 0;

    for (let b = 0; b < blocos; b++) {
      const bx = X0 + b * (larguraBloco + vao);
      const lista = ms.slice(b * linhasPorColuna, (b + 1) * linhasPorColuna);
      let cx = bx;
      d.fonte("bold", 5.6);
      for (const [nome, lw, al] of colunas) {
        const tx = al === "right" ? cx + lw - 1 : cx + 1;
        doc.text(nome.toUpperCase(), tx, topo + 3.6, { align: al === "right" ? "right" : "left" });
        cx += lw;
      }
      d.tracar(COR.tinta); doc.setLineWidth(0.5); doc.line(bx, topo + cabH, bx + larguraBloco, topo + cabH);
      lista.forEach((m, i) => {
        const ly = topo + cabH + i * lh, base = ly + lh / 2 + fs * 0.12;
        let x = bx;
        for (const [, lw, al, valor, corDe] of colunas) {
          if (al === "barra") {
            const meio = x + lw / 2, larg = Math.abs(m.saldo_mes_real) / escala * (lw / 2 - 2);
            const bh = Math.min(2.6, lh * 0.5), by = ly + (lh - bh) / 2;
            if (m.saldo_mes_real >= 0) { d.preencher(COR.mostarda); doc.rect(meio, by, larg, bh, "F"); }
            else { d.preencher(COR.papel); doc.rect(meio - larg, by, larg, bh, "F"); d.hachura(meio - larg, by, larg, bh, 0.8); }
            d.tracar(COR.tinta); doc.setLineWidth(0.25);
            if (larg > 0.1) doc.rect(m.saldo_mes_real >= 0 ? meio : meio - larg, by, larg, bh, "S");
            doc.setLineWidth(0.4); doc.line(meio, ly + 0.5, meio, ly + lh - 0.5);
          } else {
            d.fonte(al === "left" ? "bold" : "normal", fs, corDe ? corDe(m) : COR.tinta);
            doc.text(valor(m), al === "right" ? x + lw - 1 : x + 1, base, { align: al === "right" ? "right" : "left" });
          }
          x += lw;
        }
        d.tracar(COR.hachura); doc.setLineWidth(0.12);
        doc.line(bx, ly + lh, bx + larguraBloco, ly + lh);
      });
    }

    // Total: na versão de uma coluna segue as colunas; na de duas, vira uma linha corrida
    const ty = topo + cabH + linhasPorColuna * lh;
    d.tracar(COR.tinta); doc.setLineWidth(0.5); doc.line(X0, ty, X1, ty);
    const base = ty + 4.2;
    if (!duas) {
      const vals = ["Total", fmt(t.saldo_acumulado_sistema, true), fmt(t.excedente_total, true),
        fmt(t.saldo_acumulado_real, true), "", "", t.dias_sem_saida ? String(t.dias_sem_saida) : ""];
      const cores = [COR.tinta, cor(t.saldo_acumulado_sistema), COR.tinta, cor(t.saldo_acumulado_real), COR.tinta, COR.tinta, COR.neg];
      let x = X0;
      colunas.forEach(([, lw, al], i) => {
        d.fonte("bold", Math.max(fs, 6.4), cores[i]);
        if (vals[i]) doc.text(vals[i], al === "right" ? x + lw - 1 : x + 1, base, { align: al === "right" ? "right" : "left" });
        x += lw;
      });
    } else {
      d.fonte("bold", 6.6);
      doc.text(`Total: intranet ${fmt(t.saldo_acumulado_sistema, true)}, acima de 5h ${fmt(t.excedente_total, true)}, `
        + `real ${fmt(t.saldo_acumulado_real, true)}, ${t.dias_sem_saida} sem saída`, X0 + 1, base);
    }
  }

  function rodape(doc, d) {
    let x = X0;
    const y = 270;
    const caixa = (texto, fundo) => {
      d.fonte("bold", 6.6); const w = d.larg(texto) + 4;
      d.preencher(COR.papel); doc.rect(x, y, w, 5.2, "F");
      if (fundo === "hach") d.hachura(x, y, w, 5.2, 1.8, COR.grade, 0.5);
      else if (fundo) { d.preencher(fundo); doc.rect(x, y, w, 5.2, "F"); }
      d.tracar(COR.tinta); doc.setLineWidth(0.3); doc.rect(x, y, w, 5.2, "S");
      d.fonte("bold", 6.6); doc.text(texto, x + 2, y + 3.6); x += w;
    };
    const sinal = s => { d.fonte("bold", 7); doc.text(s, x + 1.6, y + 3.7); x += 5; };
    caixa("saldo real"); sinal("="); caixa("saldo da intranet", "hach"); sinal("+"); caixa("horas acima de 5h por dia", COR.mostarda);
    d.fonte("normal", 5.9, COR.tinta2);
    const nota = "Feriados, abonos, ausências e a meta mensal seguem a conta da intranet. Como a intranet zera o saldo "
      + "a cada mês, o saldo geral é a soma dos saldos reais de todos os meses. Projeto independente, sem vínculo "
      + "oficial com o TJ-PI: banco-de-horas-plum.vercel.app";
    doc.text(doc.splitTextToSize(nota, LARG), X0, y + 9.4, { lineHeightFactor: 1.35 });
  }

  async function gerar(dados, opcoes) {
    if (!window.jspdf) throw new Error("o gerador de PDF não carregou");
    if (!dados.meses.length) throw new Error("não há meses coletados");
    const [regular, negrito] = await carregarFontes();
    const doc = new window.jspdf.jsPDF({ unit: "mm", format: "a4", compress: true });
    doc.addFileToVFS("jbm-regular.ttf", regular); doc.addFont("jbm-regular.ttf", "JBM", "normal");
    doc.addFileToVFS("jbm-bold.ttf", negrito); doc.addFont("jbm-bold.ttf", "JBM", "bold");
    const r = resumir(dados), d = desenhista(doc);
    doc.setProperties({ title: `Retrospectiva do banco de horas, ${r.periodo}`, author: "Banco de horas real", creator: "banco-de-horas-real" });
    doc.setLineCap("butt");
    folha(doc, d, r, opcoes);
    cabecalho(doc, d, r, opcoes);
    saldo(doc, d, r);
    grafico(doc, d, r);
    destaques(doc, d, r);
    tabela(doc, d, r);
    rodape(doc, d);
    return doc;
  }

  window.Relatorio = { gerar, nomeArquivo };
})();
