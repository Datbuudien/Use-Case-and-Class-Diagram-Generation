package com.umlcollab.stats.domain;

import java.util.Arrays;
import java.util.Optional;

/** How a model call ended, in the words of the event (`ok`, `error`, `timeout`). */
public enum UsageStatus {

	OK("ok"), ERROR("error"), TIMEOUT("timeout");

	private final String wire;

	UsageStatus(String wire) {
		this.wire = wire;
	}

	public String wire() {
		return wire;
	}

	public static Optional<UsageStatus> fromWire(String value) {
		return Arrays.stream(values()).filter(s -> s.wire.equals(value)).findFirst();
	}
}
