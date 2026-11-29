package io.reverselens.api;
import org.springframework.boot.SpringApplication;
import org.springframework.boot.autoconfigure.SpringBootApplication;
import org.springframework.scheduling.annotation.EnableScheduling;

@SpringBootApplication
@EnableScheduling
public class ReverseLensApplication {
    public static void main(String[] args) { SpringApplication.run(ReverseLensApplication.class, args); }
}
