curl -s https://raw.githubusercontent.com/apptainer/apptainer/main/tools/install-unprivileged.sh | bash -s - ~/local
export PATH="$HOME/local/bin:$PATH"
echo 'export PATH="$HOME/local/bin:$PATH"' >> ~/.bashrc
