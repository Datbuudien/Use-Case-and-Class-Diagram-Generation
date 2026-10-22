package com.umlcollab.stats;

import org.springframework.boot.SpringApplication;

/** Runs the service against throwaway containers: `./mvnw spring-boot:test-run`. */
public class TestStatsApplication {

	public static void main(String[] args) {
		SpringApplication.from(StatsApplication::main).with(TestcontainersConfiguration.class).run(args);
	}
}
