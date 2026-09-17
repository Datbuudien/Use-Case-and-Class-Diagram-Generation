package com.umlcollab.project.domain;

import java.util.Locale;

/**
 * What a member may do with a project. Declared from the weakest to the strongest, so ordering is comparison:
 * every permission check in this service goes through {@link #atLeast(ProjectRole)}.
 */
public enum ProjectRole {

	VIEWER,
	EDITOR,
	OWNER;

	public boolean atLeast(ProjectRole minimum) {
		return compareTo(minimum) >= 0;
	}

	public static ProjectRole strongest(ProjectRole left, ProjectRole right) {
		return left.compareTo(right) >= 0 ? left : right;
	}

	/** The wire form: the API, the collaboration token and the web app all use lower case. */
	public String api() {
		return name().toLowerCase(Locale.ROOT);
	}

	/** Bean validation rejects unknown values before this is called. */
	public static ProjectRole fromApi(String value) {
		return valueOf(value.trim().toUpperCase(Locale.ROOT));
	}
}
