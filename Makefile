# Manual install (default):   sudo make install
# Distro packages override:   make install DESTDIR=$pkgdir PREFIX=/usr \
#                               UNITDIR=/usr/lib/systemd/system UDEVDIR=/usr/lib/udev/rules.d \
#                               SYSUSERSDIR=/usr/lib/sysusers.d

PREFIX     ?= /usr/local
BINDIR     ?= $(PREFIX)/bin
SYSCONFDIR ?= /etc
UNITDIR    ?= /etc/systemd/system
UDEVDIR    ?= /etc/udev/rules.d
SYSUSERSDIR ?= /etc/sysusers.d
DESTDIR    ?=

NAME = flux-pro-display

SUBST = sed -e 's|@BINDIR@|$(BINDIR)|g' -e 's|@SYSCONFDIR@|$(SYSCONFDIR)|g'

# Always regenerated: the paths depend on variables, not on file timestamps
all:
	$(SUBST) $(NAME).service.in > $(NAME).service

install:
	install -Dm755 flux_display.py               $(DESTDIR)$(BINDIR)/$(NAME)
	install -d                                   $(DESTDIR)$(UNITDIR)
	$(SUBST) $(NAME).service.in >                $(DESTDIR)$(UNITDIR)/$(NAME).service
	chmod 644                                    $(DESTDIR)$(UNITDIR)/$(NAME).service
	install -Dm644 99-antec-flux-pro-display.rules $(DESTDIR)$(UDEVDIR)/99-antec-flux-pro-display.rules
	install -Dm644 $(NAME).sysusers               $(DESTDIR)$(SYSUSERSDIR)/$(NAME).conf
	@# never overwrite a config the user has edited
	test -e $(DESTDIR)$(SYSCONFDIR)/$(NAME).conf || \
		install -Dm644 $(NAME).conf $(DESTDIR)$(SYSCONFDIR)/$(NAME).conf

uninstall:
	rm -f $(DESTDIR)$(BINDIR)/$(NAME) \
	      $(DESTDIR)$(UNITDIR)/$(NAME).service \
	      $(DESTDIR)$(UDEVDIR)/99-antec-flux-pro-display.rules \
	      $(DESTDIR)$(SYSUSERSDIR)/$(NAME).conf
	@echo "Left $(SYSCONFDIR)/$(NAME).conf in place; delete it if you no longer need it."

test:
	python3 -m unittest discover -s tests -v

clean:
	rm -f $(NAME).service
	rm -rf __pycache__ tests/__pycache__

.PHONY: all install uninstall test clean
