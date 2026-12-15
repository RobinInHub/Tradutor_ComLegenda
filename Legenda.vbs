Set fso = CreateObject("Scripting.FileSystemObject")
Set sh = CreateObject("WScript.Shell")
dir = fso.GetParentFolderName(WScript.ScriptFullName)
py = dir & "\.venv\Scripts\pythonw.exe"
If Not fso.FileExists(py) Then
  MsgBox "Ambiente nao encontrado. Rode o setup.bat primeiro.", 48, "Legenda PT"
  WScript.Quit 1
End If
sh.CurrentDirectory = dir
sh.Run """" & py & """ """ & dir & "\app.pyw""", 0, False
