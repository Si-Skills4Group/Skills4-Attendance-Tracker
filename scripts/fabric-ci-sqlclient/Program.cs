using System.Diagnostics;
using System.Text.Json;
using Microsoft.Data.SqlClient;

var start = new ProcessStartInfo("az") { RedirectStandardOutput=true, RedirectStandardError=true, UseShellExecute=false };
foreach (var arg in new[]{"account","get-access-token","--resource","https://database.windows.net/","-o","json"}) start.ArgumentList.Add(arg);
using var process = Process.Start(start)!;
var outputTask = process.StandardOutput.ReadToEndAsync();
var errorTask = process.StandardError.ReadToEndAsync();
await process.WaitForExitAsync();
var output = await outputTask;
await errorTask;
if(process.ExitCode!=0) { Console.WriteLine("{\"test\":\"dotnet_token\",\"succeeded\":false}"); return; }
using var json = JsonDocument.Parse(output);
var token = json.RootElement.GetProperty("accessToken").GetString();
foreach(var database in new[]{"s4g_silver","3649e154-3377-422e-b674-662dd915de96"}) {
  using var conn = new SqlConnection("Server=tcp:o7sfync5sacejjso37mcul4th4-h66crwwejjwepj4pmler6mi6ti.datawarehouse.fabric.microsoft.com,1433;Database="+database+";Encrypt=True;TrustServerCertificate=False;Connect Timeout=20;Pooling=False;");
  conn.AccessToken=token;
  try {
    await conn.OpenAsync();
    Console.WriteLine(JsonSerializer.Serialize(new {test="dotnet_connect",catalog=database,succeeded=true}));
    foreach(var table in new[]{"dbo.inclusion_concerns","dbo.inclusion_concern_actions","dbo.inclusion_application_barriers","dbo.learning_plan_version","dbo.learning_apprentice_version","staging_dv17.learning_onboarding_application_version"}) {
      using var cmd=conn.CreateCommand(); cmd.CommandText="SELECT TOP (0) * FROM "+table; cmd.CommandTimeout=20;
      try { using var reader=await cmd.ExecuteReaderAsync(); Console.WriteLine(JsonSerializer.Serialize(new {test="dotnet_table",table=table,select_allowed=true})); }
      catch(SqlException ex) { Console.WriteLine(JsonSerializer.Serialize(new {test="dotnet_table",table=table,select_allowed=false,number=ex.Number,state=ex.State})); }
    }
  } catch(SqlException ex) { Console.WriteLine(JsonSerializer.Serialize(new {test="dotnet_connect",catalog=database,succeeded=false,number=ex.Number,state=ex.State,severity=ex.Class})); }
  catch { Console.WriteLine("{\"test\":\"dotnet_connect\",\"succeeded\":false,\"category\":\"other\"}"); }
}
