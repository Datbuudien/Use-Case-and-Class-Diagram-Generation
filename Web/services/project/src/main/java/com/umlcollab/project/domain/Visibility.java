package com.umlcollab.project.domain;

import java.util.Locale;

/** Whether a project is reachable through a share link. A label for the project list; permissions never read it. */
public enum Visibility {

	PRIVATE,
	LINK;

	public String api() {
		return name().toLowerCase(Locale.ROOT);
	}
}
