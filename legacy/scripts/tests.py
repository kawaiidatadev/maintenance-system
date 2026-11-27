# import subprocess
# from datetime import datetime
#
# import pandas as pd
# import matplotlib.pyplot as plt
# from openpyxl.styles import Font
# from openpyxl.utils import get_column_letter
#
# # ============================================
# # CONFIGURACIÓN
# # ============================================
#
# REPO_PATH = r"C:\Users\lmacias\PycharmProjects\pythonProject"
#
# MAX_GAP_MINUTES = 60
# MIN_SESSION_MINUTES = 15
#
# OUTPUT_EXCEL = "Historial_Git.xlsx"
# OUTPUT_GRAPH = "Horas_por_dia.png"
#
# # ============================================
# # OBTENER HISTORIAL GIT
# # ============================================
#
# cmd = [
#     "git",
#     "log",
#     "--all",
#     "--date=iso-strict",
#     "--pretty=format:%H%x1f%ad%x1f%an%x1f%s"
# ]
#
# resultado = subprocess.run(
#     cmd,
#     cwd=REPO_PATH,
#     capture_output=True,
#     text=True,
#     encoding="utf-8"
# )
#
# if resultado.returncode != 0:
#     raise Exception(resultado.stderr)
#
# lineas = resultado.stdout.splitlines()
#
# # ============================================
# # PARSEAR COMMITS
# # ============================================
#
# datos = []
#
# for linea in lineas:
#
#     partes = linea.split("\x1f")
#
#     if len(partes) != 4:
#         continue
#
#     hash_commit = partes[0]
#
#     # Eliminar zona horaria para que Excel no falle
#     fecha = datetime.fromisoformat(partes[1]).replace(tzinfo=None)
#
#     autor = partes[2]
#     mensaje = partes[3]
#
#     datos.append({
#
#         "Hash": hash_commit,
#         "FechaHora": fecha,
#         "Fecha": fecha.date(),
#         "Hora": fecha.strftime("%H:%M:%S"),
#         "Autor": autor,
#         "Mensaje": mensaje
#
#     })
#
# df = pd.DataFrame(datos)
#
# df = df.sort_values("FechaHora").reset_index(drop=True)
#
# # ============================================
# # HORAS ESTIMADAS
# # ============================================
#
# resumen = []
#
# for fecha, grupo in df.groupby("Fecha"):
#
#     grupo = grupo.sort_values("FechaHora")
#
#     tiempos = list(grupo["FechaHora"])
#
#     minutos = 0
#
#     inicio = tiempos[0]
#     ultimo = tiempos[0]
#
#     for actual in tiempos[1:]:
#
#         diferencia = (actual - ultimo).total_seconds() / 60
#
#         if diferencia <= MAX_GAP_MINUTES:
#
#             ultimo = actual
#
#         else:
#
#             duracion = (ultimo - inicio).total_seconds() / 60
#
#             minutos += max(
#                 duracion,
#                 MIN_SESSION_MINUTES
#             )
#
#             inicio = actual
#             ultimo = actual
#
#     duracion = (ultimo - inicio).total_seconds() / 60
#
#     minutos += max(
#         duracion,
#         MIN_SESSION_MINUTES
#     )
#
#     resumen.append({
#
#         "Fecha": fecha,
#         "Commits": len(grupo),
#         "Horas estimadas": round(minutos / 60, 2)
#
#     })
#
# resumen_df = pd.DataFrame(resumen)
#
# # ============================================
# # RESUMEN GENERAL
# # ============================================
#
# estadisticas = pd.DataFrame({
#
#     "Concepto": [
#
#         "Primer commit",
#         "Último commit",
#         "Total commits",
#         "Días con actividad",
#         "Horas estimadas",
#         "Promedio horas/día",
#         "Promedio commits/día"
#
#     ],
#
#     "Valor": [
#
#         df["FechaHora"].min(),
#         df["FechaHora"].max(),
#         len(df),
#         len(resumen_df),
#         resumen_df["Horas estimadas"].sum(),
#         round(resumen_df["Horas estimadas"].mean(),2),
#         round(resumen_df["Commits"].mean(),2)
#
#     ]
#
# })
#
# # ============================================
# # GRAFICA
# # ============================================
#
# plt.figure(figsize=(14,6))
#
# plt.plot(
#     resumen_df["Fecha"],
#     resumen_df["Horas estimadas"],
#     marker="o"
# )
#
# plt.title("Horas estimadas de desarrollo por día")
#
# plt.xlabel("Fecha")
#
# plt.ylabel("Horas")
#
# plt.grid(True)
#
# plt.tight_layout()
#
# plt.savefig(
#     OUTPUT_GRAPH,
#     dpi=200
# )
#
# plt.close()
#
# # ============================================
# # EXCEL
# # ============================================
#
# with pd.ExcelWriter(
#         OUTPUT_EXCEL,
#         engine="openpyxl"
# ) as writer:
#
#     df.to_excel(
#         writer,
#         sheet_name="Commits",
#         index=False
#     )
#
#     resumen_df.to_excel(
#         writer,
#         sheet_name="Horas",
#         index=False
#     )
#
#     estadisticas.to_excel(
#         writer,
#         sheet_name="Resumen",
#         index=False
#     )
#
#     workbook = writer.book
#
#     for hoja in workbook.sheetnames:
#
#         ws = workbook[hoja]
#
#         ws.freeze_panes = "A2"
#
#         for cell in ws[1]:
#             cell.font = Font(bold=True)
#
#         for column_cells in ws.columns:
#
#             longitud = max(
#                 len(str(c.value))
#                 if c.value is not None
#                 else 0
#                 for c in column_cells
#             )
#
#             letra = get_column_letter(
#                 column_cells[0].column
#             )
#
#             ws.column_dimensions[letra].width = min(
#                 longitud + 3,
#                 60
#             )
#
# print()
# print("="*60)
# print("Archivo Excel generado:")
# print(OUTPUT_EXCEL)
# print()
# print("Gráfica generada:")
# print(OUTPUT_GRAPH)
# print("="*60)