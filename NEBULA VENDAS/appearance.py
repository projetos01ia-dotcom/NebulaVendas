"""Componentes do estúdio de aparência."""
SURFACES = [
    ("obsidian","Obsidiana & Esmeralda","Escuro profundo · Padrão executivo"),
    ("crystal","Cristal Glass","Modo claro · Vidro translúcido"),
    ("amethyst","Ametista & Obsidiana","Preto aveludado · Roxo imperial"),
    ("liquid","Vidro Líquido","Vidro transparente · Reflexos suaves"),
    ("smoked","Vidro Escuro","Vidro fumê · Reflexos suaves"),
    ("salmon","Salmão","tema padrão classe"),
]
PALETTE = [("#10B981","Esmeralda"),("#8B5CF6","Violeta"),("#D97706","Âmbar"),("#2563EB","Azul"),("#06B6D4","Ciano")]

def studio():
    surfaces="".join(f'<button type="button" data-surface="{key}"><i class="sample {key}"></i><span><b>{title}</b><small>{desc}</small></span></button>' for key,title,desc in SURFACES)
    colors="".join(f'<button type="button" data-swatch="{color}" style="--swatch:{color}" aria-label="{name}" title="{name}"></button>' for color,name in PALETTE)
    return f'''<div class="studio-host"><button type="button" class="studio-trigger" popovertarget="appearance"><i></i> Personalizar tema</button>
    <section id="appearance" popover="auto" aria-labelledby="studio-title"><header><strong id="studio-title">✧ &nbsp; Estúdio de Aparência &amp; Paletas</strong>
    <button type="button" popovertarget="appearance" popovertargetaction="hide" aria-label="Fechar estúdio">×</button></header>
    <fieldset><legend>1. Atmosfera e superfície</legend>{surfaces}</fieldset>
    <fieldset><legend>2. Paleta de destaque</legend><div class="swatches">{colors}<label class="custom-swatch" title="Escolher cor personalizada">◉<input type="color" aria-label="Cor personalizada" id="custom-accent"></label></div></fieldset>
    <footer><label for="hex-accent">Código hex ativo</label><input id="hex-accent" value="#10B981" maxlength="7" spellcheck="false" aria-label="Código hexadecimal da cor"></footer></section></div>'''
