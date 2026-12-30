import com.aventstack.extentreports.*;
import com.aventstack.extentreports.reporter.ExtentSparkReporter;
import java.nio.file.*;

public class Report {
    public static void main(String[] args) throws Exception {
        java.util.TimeZone.setDefault(java.util.TimeZone.getTimeZone("UTC"));
        java.util.Locale.setDefault(java.util.Locale.US);
        var report = new ExtentReports();
        report.setReportUsesManualConfiguration(true);
        var spark = new ExtentSparkReporter(args[1]);
        spark.config().setOfflineMode(true);
        spark.config().setTimeStampFormat("yyyy-MM-dd HH:mm:ss.SSS 'UTC'");
        report.attachReporter(spark);
        for (String row : Files.readAllLines(Path.of(args[0]))) {
            String[] fields = row.split("\\t");
            long start = Long.parseLong(fields[3]), stop = Long.parseLong(fields[4]);
            if (stop < start) throw new IllegalArgumentException("Invalid recorded interval");
            var test = report.createTest(fields[0]).log(Status.valueOf(fields[1]), fields[2]).getModel();
            test.setStartTime(new java.util.Date(start));
            test.setEndTime(new java.util.Date(stop));
            test.getLogs().get(0).setTimestamp(test.getEndTime());
        }
        report.getReport().setStartTime(new java.util.Date(Long.parseLong(args[2])));
        report.getReport().setEndTime(new java.util.Date(Long.parseLong(args[3])));
        report.flush();
    }
}
