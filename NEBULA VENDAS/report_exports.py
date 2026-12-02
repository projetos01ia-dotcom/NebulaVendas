"""Exportações da mesma captura exibida na prévia."""
import io
import sys
from pathlib import Path
from xml.sax.saxutils import escape
from reports import HEADERS, currency, filter_text, series, metric_values

local_libs=Path(__file__).resolve().parent/".report-libs"
if local_libs.is_dir():
    sys.path.insert(0,str(local_libs))

def excel(data):
    import xlsxwriter
    stream=io.BytesIO()
    book=xlsxwriter.Workbook(stream,{"in_memory":True,"strings_to_formulas":False,"strings_to_urls":False})
    cover=book.add_worksheet("Capa")
    sales="indicators" in data
    pages=[(item,book.add_worksheet(item["title"])) for item in data.get("indicators",[]) if data["charts"]]
    summary=book.add_worksheet("Dashboard") if data["charts"] and not sales else None
    stock="kind" in data
    headers=data.get("headers",HEADERS)
    detail=book.add_worksheet("Dados" if data.get("kind")=="custom" else "Vendas" if sales else "Estoque" if stock else "Lançamentos")
    title=book.add_format({"bold":True,"font_size":18,"font_color":"#11664E"})
    header=book.add_format({"bold":True,"bg_color":"#125946","font_color":"white","text_wrap":True})
    amount=book.add_format({"num_format":'"R$" #,##0.00'})
    cover.set_column("A:A",32)
    cover.set_column("B:B",60)
    cover.hide_gridlines(2)
    cover.write_string(1,0,"NebulaVendas")
    cover.merge_range("A4:B5",data["title"],title)
    current=7
    for label,value in (data["filters"] or {"Filtros":filter_text(data)}).items():
        cover.write_row(current,0,[label,value])
        current+=1
    if data.get("note"):cover.merge_range(current+1,0,current+3,1,data["note"],book.add_format({"text_wrap":True}))
    if sales or data.get("kind")=="custom":
        current+=6
        for label,value in metric_values(data):
            cover.write_string(current,0,label)
            if label in data["money_metrics"]:cover.write_number(current,1,data["money_metrics"][label]/100,amount)
            else:cover.write_number(current,1,value)
            current+=1
    for item,sheet in pages:
        sheet.set_column("A:A",35)
        sheet.set_column("B:D",17)
        sheet.write_string(0,0,item["title"],title)
        sheet.merge_range("A3:H3",item["description"])
        sheet.write_row(4,0,[item["heading"],"Vendas","Peças","Faturamento"],header)
        for index,(key,orders,units,revenue) in enumerate(item["values"],5):
            sheet.write_row(index,0,[key,orders,units])
            sheet.write_number(index,3,revenue/100,amount)
        if item["values"]:
            end=4+len(item["values"])
            chart=book.add_chart({"type":"bar"})
            name=sheet.get_name()
            chart.add_series({"categories":[name,5,0,end,0],"values":[name,5,item["metric"],end,item["metric"]],"fill":{"color":"#149C76"}})
            chart.set_legend({"none":True})
            chart.set_y_axis({"reverse":True})
            sheet.insert_chart("F5",chart)
        else:sheet.write_string(5,0,"Nenhuma venda encontrada.")
        sheet.set_landscape()
        sheet.fit_to_pages(1,1)
    if summary:
        current=2
        summary.set_column("A:B",32)
        summary.write_string(0,0,"Dashboard",title)
        for label,value in metric_values(data):
            summary.write_string(current,0,label)
            if label in data.get("money_metrics",{}):summary.write_number(current,1,data["money_metrics"][label]/100,amount)
            else:summary.write_number(current,1,data["total"]/100 if label=="Valor das peças" and "total" in data else value,amount if label=="Valor das peças" and "total" in data else None)
            current+=1
        for label,counts in series(data):
            current+=2
            summary.write_row(current,0,[label,"Valor (R$)" if (label==data.get("money_rank") or label in data.get("money_ranks",())) else "Quantidade"],header)
            start=current+1
            for key,val in counts.items():
                current+=1
                summary.write_string(current,0,key)
                if (label==data.get("money_rank") or label in data.get("money_ranks",())):summary.write_number(current,1,val/100,amount)
                else:summary.write_number(current,1,val)
            if counts:
                chart=book.add_chart({"type":"bar"})
                chart.add_series({"categories":["Dashboard",start,0,current,0],"values":["Dashboard",start,1,current,1],"fill":{"color":"#149C76"}})
                chart.set_title({"name":label})
                chart.set_legend({"none":True})
                chart.set_x_axis({"min":0} if min(counts.values())>=0 else {})
                summary.insert_chart(start-1,3,chart)
                current=max(current,start+15)
    for i,width in enumerate([20,36,24,13,27,20,16,16,20] if stock else [11,22,26,17,22,22,10,19,35,26,12,18,22,18]):
        detail.set_column(i,i,width)
    for col in data.get("money_columns",()):detail.set_column(col,col,19)
    detail.write_row(0,0,headers,header)
    detail.freeze_panes(1,2)
    for i,row in enumerate(data["rows"],1):
        if stock:
            detail.write_row(i,0,row)
            for col in data.get("money_columns",()):
                if row[col] is not None:detail.write_number(i,col,row[col]/100,amount)
            continue
        detail.write_row(i,0,row[:-1])
        if row[-1] is not None:detail.write_number(i,len(row)-1,row[-1]/100,amount)
    detail.autofilter(0,0,len(data["rows"]),len(headers)-1)
    book.close()
    return stream.getvalue()

def pdf(data):
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4,landscape
    from reportlab.lib.styles import getSampleStyleSheet,ParagraphStyle
    from reportlab.platypus import SimpleDocTemplate,Paragraph,Spacer,LongTable,TableStyle,Table,PageBreak,KeepInFrame
    from reportlab.graphics.shapes import Drawing,Rect
    stream=io.BytesIO()
    doc=SimpleDocTemplate(stream,pagesize=landscape(A4),rightMargin=30,leftMargin=30,topMargin=30,bottomMargin=34,title=data["title"])
    styles=getSampleStyleSheet()
    small=ParagraphStyle("Detail",fontName="Helvetica",fontSize=8,leading=11,splitLongWords=True)
    def paragraph(text,style=small):
        return Paragraph(escape(str(text)),style)
    ink=colors.HexColor("#123b35")
    cover_brand=ParagraphStyle("Brand",fontName="Helvetica-Bold",fontSize=14,leading=20,textColor=ink)
    cover_title=ParagraphStyle("Cover",fontName="Helvetica-Bold",fontSize=34,leading=40,textColor=ink)
    blocks=[Spacer(1,62),paragraph("NebulaVendas",cover_brand),Spacer(1,40),
            paragraph(data["title"],cover_title),Spacer(1,18),paragraph(filter_text(data),styles["BodyText"])]
    if data.get("note"):blocks.extend([Spacer(1,15),paragraph(data["note"])])
    if data.get("kind")=="custom":blocks.extend([Spacer(1,16),paragraph("   |   ".join(f"{k}: {v}" for k,v in metric_values(data)),styles["Heading2"])])
    if "indicators" in data:
        blocks.extend([Spacer(1,20),paragraph("   |   ".join(f"{k}: {v}" for k,v in metric_values(data)),styles["Heading2"])])
        for item in data["indicators"] if data["charts"] else ():
            blocks.extend([PageBreak(),paragraph(item["title"],styles["Heading1"]),paragraph(item["description"]),Spacer(1,15)])
            if not item["values"]:
                blocks.append(paragraph("Nenhuma venda encontrada."))
                continue
            metric=item["metric"]
            maximum=max(row[metric] for row in item["values"]) or 1
            chart_rows=[[paragraph(k,styles["Heading4"]) for k in (item["heading"],("","Vendas","Peças","Faturamento")[metric],"Vendas","Peças","Faturamento")]]
            for row in item["values"]:
                bar=Drawing(210,12)
                bar.add(Rect(0,2,205,7,fillColor=colors.HexColor("#e0ebe8"),strokeColor=None))
                bar.add(Rect(0,2,205*row[metric]/maximum,7,fillColor=colors.HexColor("#169776"),strokeColor=None))
                chart_rows.append([paragraph(row[0]),bar,paragraph(row[1]),paragraph(row[2]),paragraph(currency(row[3]))])
            chart_table=Table(chart_rows,colWidths=[185,220,70,70,110],hAlign="LEFT")
            chart_table.setStyle(TableStyle([("VALIGN",(0,0),(-1,-1),"MIDDLE"),("ROWBACKGROUNDS",(0,1),(-1,-1),[colors.white,colors.HexColor("#eff6f4")])]))
            blocks.append(KeepInFrame(750,415,[chart_table],mode="shrink"))
    elif data["charts"]:
        blocks.extend([PageBreak(),paragraph("Dashboard",styles["Title"])])
        chart_blocks=[]
        chart_blocks.append(paragraph("   |   ".join(f"{label}: {value}" for label,value in metric_values(data)),styles["Heading2"]))
        for name,counts in series(data):
            chart_blocks.append(paragraph(name,styles["Heading3"]))
            if not counts:chart_blocks.append(paragraph("Sem dados para o período."))
            rows=[]
            ordered=sorted(counts.items(),key=lambda item:-item[1])
            if len(ordered)>8 and data.get("kind")!="custom":ordered=ordered[:7]+[("Demais destinos",sum(v for _,v in ordered[7:]))]
            for key,value in ordered:
                bar=Drawing(235,12)
                bar.add(Rect(0,2,228,7,fillColor=colors.HexColor("#e0ebe8"),strokeColor=None))
                bar.add(Rect(0,2,228*abs(value)/(max(abs(v) for _,v in ordered) or 1),7,fillColor=colors.HexColor("#169776"),strokeColor=None))
                rows.append([paragraph(key),bar,paragraph(currency(value) if (name==data.get("money_rank") or name in data.get("money_ranks",())) else value)])
            if rows:chart_blocks.append(Table(rows,colWidths=[215,245,100],hAlign="LEFT"))
            if data.get("kind")=="custom":
                blocks.append(KeepInFrame(750,430,chart_blocks,mode="shrink"))
                chart_blocks=[]
                if name!=next(reversed(data["rankings"])):blocks.append(PageBreak())
        if chart_blocks:blocks.append(KeepInFrame(750,430,chart_blocks,mode="shrink"))
    blocks.append(PageBreak())
    stock="kind" in data
    blocks.append(paragraph("Detalhes do relatório" if data.get("kind")=="custom" else "Detalhamento por produto" if stock else "Detalhamento por unidade",styles["Heading2"]))
    headings=data["headers"] if stock else ("Lote / abertura","Fornecedor / etapa","Inclusão / conferência","Peça / referência","Descrição / cor / tamanho","Código / destino","Valor")
    white=ParagraphStyle("White",parent=small,fontName="Helvetica-Bold",textColor=colors.white)
    rows=[[paragraph(h,white) for h in headings]]
    def cell(*values):
        return Paragraph("<br/>".join(escape(str(v)) for v in values if v not in (None,"")) or "—",small)
    for r in data["rows"]:
        if stock:
            rows.append([cell(currency(v) if v is not None and i in data.get("money_columns",()) else v) for i,v in enumerate(r)])
            continue
        rows.append([cell(f"LT-{r[0]:04}",r[1]),cell(r[2],r[3]),cell(r[4],r[5]),cell(f"#{r[6]}" if r[6] else "Sem peças",r[7]),cell(r[8],r[9],r[10]),cell(r[11],r[12]),cell(currency(r[13]) if r[13]!=None else "")])
    if data["rows"]:
        widths=[78,141,93,56,112,82]+([56,56,75] if data.get("kind")=="movements" else [74]) if stock else [90,108,105,95,163,106,75]
        if data.get("kind")=="valuation":widths=[60,91,64,48,80,57,44,39,48,76,76,77]
        if "indicators" in data:widths=[42,85,77,73,140,95,78,66,80]
        if data.get("kind")=="inventory":widths=[75,140,110,90,68,66,74,92]
        if data.get("kind")=="custom":widths=[750/len(headings)]*len(headings)
        table=LongTable(rows,colWidths=widths,repeatRows=1,splitInRow=1,hAlign="LEFT")
        table.setStyle(TableStyle([("BACKGROUND",(0,0),(-1,0),colors.HexColor("#125946")),("ROWBACKGROUNDS",(0,1),(-1,-1),[colors.white,colors.HexColor("#eff6f4")]),("VALIGN",(0,0),(-1,-1),"TOP")]))
        blocks.append(table)
    else:blocks.append(paragraph("Nenhum registro encontrado com esses filtros."))
    def footer(canvas,doc):
        if doc.page==1:
            canvas.setFillColor(colors.HexColor("#f1f7f5"))
            canvas.rect(0,0,*doc.pagesize,fill=1,stroke=0)
            canvas.setFillColor(colors.HexColor("#149c76"))
            canvas.rect(0,0,12,doc.pagesize[1],fill=1,stroke=0)
        canvas.setFillColor(colors.HexColor("#31504a"))
        canvas.setFont("Helvetica",8)
        canvas.drawRightString(doc.pagesize[0]-32,17,f"NebulaVendas   |   {doc.page}")
    doc.build(blocks,onFirstPage=footer,onLaterPages=footer)
    return stream.getvalue()
