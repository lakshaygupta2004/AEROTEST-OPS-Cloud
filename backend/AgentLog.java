import java.io.*;
import java.nio.charset.StandardCharsets;
import org.apache.logging.log4j.LogManager;
import org.apache.logging.log4j.core.config.Configurator;
import org.apache.logging.log4j.core.config.builder.api.*;

public final class AgentLog {
    public static void main(String[] args) throws Exception {
        var b = ConfigurationBuilderFactory.newConfigurationBuilder();
        var root = b.newRootLogger(org.apache.logging.log4j.Level.INFO);
        for (String name : "combined agent01 agent02 agent03 agent04 agent05 agent06 tdm audit error support outlook mobile validation copilot repair validator execution".split(" ")) {
            var file = b.newAppender(name, "RollingFile")
                .addAttribute("ignoreExceptions",false).addAttribute("createOnDemand",true)
                .addAttribute("fileName",name+".log")
                .addAttribute("filePattern",name+"-%d{"+args[1]+"}-%i.log.gz")
                .add(b.newLayout("PatternLayout").addAttribute("pattern","%m%n"))
                .addComponent(b.newComponent("Policies").addComponent(b.newComponent("TimeBasedTriggeringPolicy")).addComponent(
                    b.newComponent("SizeBasedTriggeringPolicy").addAttribute("size",args[0])))
                .addComponent(b.newComponent("DefaultRolloverStrategy").addAttribute("max",Integer.parseInt(args[2])));
            b.add(file);
            if (name.equals("combined")) root.add(b.newAppenderRef(name));
            else {
                var logger=b.newLogger(name,org.apache.logging.log4j.Level.DEBUG).add(b.newAppenderRef(name));
                if (name.equals("error")) logger.addAttribute("additivity",false);
                b.add(logger);
            }
        }
        b.add(root);
        Configurator.initialize(b.build());
        var input = new BufferedReader(new InputStreamReader(System.in, StandardCharsets.UTF_8));
        for (String row; (row=input.readLine())!=null;) {
            String[] parts=row.split(" ",2);
            String payload=parts[1].startsWith("{") ? parts[1] : row;
            boolean error=payload.contains("\"level\":\"ERROR\"");
            LogManager.getLogger(parts[0]).log(error ? org.apache.logging.log4j.Level.ERROR :
                org.apache.logging.log4j.Level.INFO,payload);
            if(error) LogManager.getLogger("error").error(payload);
            System.out.println("ok");
        }
        LogManager.shutdown();
    }
}
